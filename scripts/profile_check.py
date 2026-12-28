"""Exercise an actual loopback worker and the profile's default retrieval path."""

import argparse
import asyncio
from uuid import uuid4

import httpx

from scripts.demo_accounts import temporary_user

URL = "http://127.0.0.1:8000/api/v1/"


async def check(profile: str) -> None:
    expected = 2 if profile == "lite" else 4
    async with (
        httpx.AsyncClient(base_url=URL, trust_env=False, timeout=45) as reader,
        httpx.AsyncClient(base_url=URL, trust_env=False, timeout=45) as other,
        temporary_user(reader),
        temporary_user(other),
    ):
        marker = uuid4().hex
        question = "When is the museum open?"
        result = await reader.post(
            "documents",
            files={
                "files": (
                    "hours.md",
                    f"# Museum hours\nThe museum opens at noon on Sundays.\nReference {marker}.".encode(),
                )
            },
        )
        doc = result.raise_for_status().json()["items"][0]
        for _ in range(180):
            state = (await reader.get("ingestion-jobs/" + doc["job_id"])).raise_for_status().json()
            if state["stage"] == "ready":
                break
            if state["stage"] in {"failed", "cancelled"}:
                raise RuntimeError("Ingestion failed")
            await asyncio.sleep(0.5)
        else:
            raise TimeoutError("Indexing timed out")
        query = {"query": question}
        search = (await reader.post("search", json=query)).raise_for_status().json()
        rows = search["items"]
        if search["pipeline"] != expected or len(rows) != 1 or marker not in rows[0]["content"]:
            raise RuntimeError("Unexpected pipeline or missing private evidence")
        if ("rerank_score" in rows[0]) != (expected >= 3):
            raise RuntimeError("Unexpected reranking behavior")
        if (await other.post("search", json=query)).raise_for_status().json()["items"]:
            raise RuntimeError("Another account received search results")
        if (await other.get("documents/" + doc["document_id"])).status_code != 404:
            raise RuntimeError("Document accessible outside its owner")
        print(f"Verified {profile}, V{expected}, live indexing and two-account isolation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["standard", "lite", "development", "evaluation"])
    asyncio.run(check(parser.parse_args().profile))
