import asyncio
from unittest.mock import patch

from evaluations.fixtures import load
from evaluations.runner import hits, summarize
from tests.test_accounts import account


def test_frozen_dataset_and_deduplication() -> None:
    corpus, cases = load()
    assert len(corpus) == 60 and len(cases) == 100
    assert sum(c["split"] == "heldout" for c in cases) == 30
    case = cases[0]
    ref = case["evidence"][0]
    row = {"filename": ref["source"], "start_offset": 0, "end_offset": ref["end"]}
    assert hits(case, [row, row]) == [1]
    assert (
        summarize([{"timings": {}, "scores": {"precision": None}}])["metrics"]["precision"]["value"]
        is None
    )


def test_private_evaluations_and_token_scopes() -> None:
    async def demo() -> None:
        async with account() as (a, _), account() as (b, _):
            path = "evaluations/runs"
            source = "evaluations/datasets"
            registered = (await a.post(source, json={"revision": 1})).raise_for_status().json()
            assert (await a.get(source)).json()["items"][0]["cases"] == 70
            assert (await b.get(source)).json()["items"] == []
            assert (
                await b.post(path, json={"pipeline": 1, "dataset_id": registered["id"]})
            ).status_code == 404
            assert (await a.get(path)).json()["items"] == []
            assert (await a.get("evaluations/reports")).json()["items"]
            assert (await a.post(path, json={"split": "heldout", "pipeline": 1})).status_code == 422
            token = (
                await a.post("api-tokens", json={"label": "Reader", "scopes": ["evaluations:read"]})
            ).json()["token"]
            headers = {"Authorization": "Bearer " + token}
            assert (await a.post(path, json={"pipeline": 2}, headers=headers)).status_code == 403
            op = (await a.post(path, json={"pipeline": 1})).raise_for_status().json()
            url = path + "/" + op["id"]
            assert (await b.get(url)).status_code == 404
            assert (await b.post(url + "/cancel")).status_code == 404
            report = (await a.get(url, headers=headers)).raise_for_status().json()
            assert report["status"] == "completed" and len(report["cases"]) == 70
            assert report["metrics"]["recall"]["value"] > 0
            assert (await a.post(url + "/cancel")).status_code == 409
            assert (await a.get("documents")).json()["items"] == []
            with patch("apps.api.evaluations.benchmark_index", side_effect=ValueError("sensitive")):
                failed = (await a.post(path, json={"pipeline": 3})).json()
                failure = await a.get(path + "/" + failed["id"])
                assert failure.json()["status"] == "failed" and "sensitive" not in failure.text
            with patch("apps.api.evaluations.execute"):
                job = (await a.post(path, json={"pipeline": 2})).json()
                assert (await a.post(path, json={"pipeline": 2})).status_code == 409
                assert (await a.post(path + "/" + job["id"] + "/cancel")).status_code == 200
            assert (await a.get(path)).json()["items"][0]["status"] == "cancelled"

    asyncio.run(demo())
