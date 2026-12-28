import asyncio
from uuid import uuid4

from tests.test_accounts import account


def test_upload_replay_and_isolation() -> None:
    async def scenario() -> None:
        async with account() as (client, _), account() as (other, _):
            key = {"Idempotency-Key": str(uuid4())}
            data = b"# Travel\n\nThe rail allowance is 44 credits."
            batch = [("files", ("../guide.md", data)), ("files", ("bad.exe", b"bad"))]
            response = await client.post("documents", files=batch, headers=key)
            assert response.status_code == 202, response.text
            good, bad = response.json()["items"]
            assert good["status"] == "queued" and good["filename"] == "guide.md"
            assert bad["status"] == "rejected"
            assert (
                await client.post("documents", files=batch, headers=key)
            ).json() == response.json()
            assert (
                await client.post(
                    "documents", files={"files": ("other.txt", b"changed")}, headers=key
                )
            ).status_code == 409
            duplicate = (
                await client.post("documents", files={"files": ("copy.txt", data)})
            ).json()["items"][0]
            assert (
                duplicate["status"] == "duplicate"
                and duplicate["document_id"] == good["document_id"]
            )
            job = "ingestion-jobs/" + good["job_id"]
            state = (await client.get(job)).json()
            assert state["stage"] == "ready", state
            assert (await other.get(job)).status_code == 404
            doc = "documents/" + good["document_id"]
            path = doc + "/versions/" + good["version_id"] + "/content"
            assert (await client.get(path)).content == data
            assert (await other.get(path)).status_code == 404
            assert (await other.delete(doc)).status_code == 404
            events = await client.get(job + "/events", headers={"Last-Event-ID": "2"})
            assert "id: 1\n" not in events.text and "ready" in events.text
            assert (await client.delete(doc)).status_code == 204
            assert (await client.get(path)).status_code == 404
            assert (await client.get("documents")).json()["items"] == []

    asyncio.run(scenario())
