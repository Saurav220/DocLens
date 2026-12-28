import asyncio

from packages.rag.search import rewrite
from tests.test_accounts import account


def test_named_comparison_prioritizes_both_memos_before_top_k() -> None:
    from packages.rag.search import rank_passages

    rows = [
        {"filename": f"{name}.md", "content": name, "rerank_score": 5 - i}
        for i, name in enumerate(["Baker note", "Mason note", "Lane note", "Baker guide"])
    ]
    rank_passages("Do the Baker note and guide agree on the price?", rows)
    assert [item["content"] for item in rows] == [
        "Baker note",
        "Baker guide",
        "Mason note",
        "Lane note",
    ]
    rank_passages("What is the price?", rows)
    assert rows[1]["content"] == "Mason note"


def test_followup_resolves_the_subject_without_repeating_the_question() -> None:
    assert (
        rewrite("What is the best time to visit it?", "How long is the Ridge Trail?")
        == "What is the best time to visit the Ridge Trail?"
    )
    assert (
        rewrite("What day does it leave?", "Is the westbound shuttle free?")
        == "What day does the westbound shuttle leave?"
    )
    assert (
        rewrite("When does the library open?", "What is a trail?") == "When does the library open?"
    )


def test_search_respects_selection_and_owner() -> None:
    async def scenario() -> None:
        async with account() as (a, _), account() as (b, _):
            records = (
                await a.post(
                    "documents",
                    files=[
                        (
                            "files",
                            ("a.md", b"# Travel\nEmployees can claim 45 credits for rail travel."),
                        ),
                        ("files", ("b.md", b"# Catering\nVisitors can order salads at the cafe.")),
                    ],
                )
            ).json()["items"]
            payload = {"query": "How much can I claim for rail travel?", "pipeline": 1}
            page = (await a.get("documents?limit=1")).json()
            assert len(page["items"]) == 1 and page["next_cursor"]
            last = (await a.get("documents?limit=1&cursor=" + page["next_cursor"])).json()
            assert last["items"][0]["id"] != page["items"][0]["id"] and last["next_cursor"] is None
            assert (await a.get("documents?limit=0")).status_code == 422
            for pipeline in (2, 3, 4):
                results = (await a.post("search", json={**payload, "pipeline": pipeline})).json()
                assert results["items"][0]["document_id"] == records[0]["document_id"]
                assert results["items"][0]["lexical_rank"] == 1
                assert ("rerank_score" in results["items"][0]) == (pipeline > 2)
            result = await a.post("search", json=payload)
            assert result.status_code == 200, result.text
            assert result.json()["items"][0]["document_id"] == records[0]["document_id"]
            assert (await b.post("search", json=payload)).json()["items"] == []
            restricted = {**payload, "document_ids": [records[1]["document_id"]]}
            assert all(
                x["filename"] == "b.md"
                for x in (await a.post("search", json=restricted)).json()["items"]
            )
            assert (await b.post("search", json=restricted)).status_code == 404
            assert (await a.post("search", json={**payload, "document_ids": []})).status_code == 422
            assert (await a.post("search", json={"query": "What " * 520})).status_code == 422

    asyncio.run(scenario())
