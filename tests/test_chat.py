import asyncio
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import text

from tests.test_accounts import account
from tests.test_versions import upload
from workers.app import owner_transaction


def test_chat_citation_stays_bound_and_stale_selection_is_blocked() -> None:
    async def scenario() -> None:
        async with account() as (a, _), account() as (b, _):
            doc = await upload(a)
            chat = (
                (await a.post("conversations", json={"document_ids": [doc["document_id"]]}))
                .raise_for_status()
                .json()
            )
            chat_url = "conversations/" + chat["id"]
            question = {"conversation_id": chat["id"], "question": "Which version is this?"}
            key = {"Idempotency-Key": str(uuid4())}
            with patch(
                "packages.rag.answers.complete",
                return_value=({"answerable": True, "sentences": [1], "conflict": False}, {}),
            ) as llm:
                op = (
                    (await a.post("messages", json=question, headers=key)).raise_for_status().json()
                )
                assert (await a.post("messages", json=question, headers=key)).json() == op
                assert llm.call_count == 1
            path = "messages/" + op["id"]
            assert (await b.get(path)).status_code == 404
            assert (await b.get(chat_url)).status_code == 404
            assert (await b.get(path + "/events")).status_code == 404
            reply = (await a.get(path)).json()
            assert reply["content"] == "First version [1]", reply
            assert (await a.get(path + "/diagnostics")).json()["candidates"]
            assert (await b.get(path + "/diagnostics")).status_code == 404
            assert (
                await a.post("feedback", json={"message_id": op["id"], "vote": 1})
            ).status_code == 200
            assert len((await a.get(chat_url + "/messages")).json()["items"]) == 2
            events = (await a.get(path + "/events")).text
            assert events.index("validating") < events.index("First version")
            assert (
                "id: 1\n"
                not in (await a.get(path + "/events", headers={"Last-Event-ID": "2"})).text
            )
            saved = "documents/" + doc["document_id"]
            await a.post(saved + "/versions", files={"file": ("new.txt", b"Second version")})
            assert (await a.get(path + "/citations/1")).json()["version_id"] == doc["version_id"]
            await a.delete(saved)
            assert (await a.get(path + "/citations/1")).status_code == 410
            assert (await a.get(path)).json()["citations"][0]["available"] is False
            assert (await a.post("messages", json=question)).status_code == 409
            assert (await a.delete(chat_url)).status_code == 204
            assert (await a.get(path)).status_code == 404

    asyncio.run(scenario())


def test_temporary_chat_has_no_database_history() -> None:
    async def scenario() -> None:
        async with account() as (client, _):
            owner = UUID((await client.get("users/me")).json()["id"])
            await upload(client)
            with patch(
                "packages.rag.answers.complete",
                return_value=({"answerable": True, "sentences": [1], "conflict": False}, {}),
            ):
                op = (
                    (
                        await client.post(
                            "messages",
                            json={"question": "Which version is this?", "temporary": True},
                        )
                    )
                    .raise_for_status()
                    .json()
                )
            path = "messages/" + op["id"]
            assert (await client.get(path)).json()["content"] == "First version [1]"
            with owner_transaction(owner) as db:
                for table in (
                    "conversations",
                    "messages",
                    "retrieval_runs",
                    "citations",
                    "request_keys",
                ):
                    assert db.scalar(text(f"SELECT count(*) FROM {table}")) == 0
            assert (await client.delete(path)).status_code == 204
            assert (await client.get(path)).status_code == 404

    asyncio.run(scenario())
