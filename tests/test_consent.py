import asyncio
import json
from unittest.mock import patch

import httpx
from pydantic import HttpUrl, SecretStr

from apps.api.database import settings
from tests.test_accounts import account
from tests.test_versions import upload


def test_no_cloud_fallback_and_single_use_disclosure() -> None:
    async def scenario() -> None:
        async with account() as (client, _):
            await upload(client)
            payload = {"temporary": True, "question": "Which version is this?"}
            preview = "messages/cloud-preview"
            assert (await client.post(preview, json=payload)).status_code == 403
            with patch.object(settings, "cloud_key", None):
                user = (await client.get("users/me")).raise_for_status().json()
                assert user["inference"] == "local" and not user["cloud_available"]
                disabled = await client.patch("users/me", json={"inference": "cloud"})
                assert disabled.status_code == 409
            with (
                patch.object(settings, "cloud_key", SecretStr("testing")),
                patch.object(
                    settings, "cloud_endpoint", HttpUrl("https://example.invalid/complete")
                ),
                patch.object(settings, "cloud_model", "fixture"),
                patch.object(
                    httpx.Client, "post", side_effect=httpx.ConnectError("hidden provider detail")
                ) as post,
            ):
                selected = (
                    await client.patch("users/me", json={"inference": "cloud"})
                ).raise_for_status()
                assert selected.json()["cloud_available"]
                assert "testing" not in selected.text and "example.invalid" not in selected.text
                op = (await client.post("messages", json=payload)).json()
                status = (await client.get("messages/" + op["id"])).json()
                assert status["failure_code"] == "inference_unavailable" and not status["content"]
                assert post.call_count == 1 and post.call_args.args[0].startswith(
                    "http://127.0.0.1"
                )
                data = (await client.post(preview, json=payload)).raise_for_status().json()
                assert "First version" in data["prompt"] and payload["question"] in data["prompt"]
                assert data["provider"] == "example.invalid" and post.call_count == 1
                post.side_effect = None
                post.return_value = httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {"answerable": True, "conflict": False, "sentences": [1]}
                                    )
                                }
                            }
                        ]
                    },
                    request=httpx.Request("POST", "https://example.invalid/complete"),
                )
                approved = {**payload, "cloud_consent": data["digest"]}
                task = (await client.post("messages", json=approved)).raise_for_status().json()
                assert (await client.get("messages/" + task["id"])).json()[
                    "content"
                ] == "First version [1]"
                assert post.call_args.kwargs["json"]["messages"][1]["content"] == data["prompt"]
                assert post.call_args.args[0] == "https://example.invalid/complete"
                assert (await client.post("messages", json=approved)).status_code == 409
                assert post.call_count == 2
                fresh = (await client.post(preview, json=payload)).json()["digest"]
                assert (
                    await client.post(
                        "messages",
                        json={**approved, "question": "Different?", "cloud_consent": fresh},
                    )
                ).status_code == 409
                assert post.call_count == 2
                with patch.object(settings, "cloud_key", None):
                    offline = (await client.get("users/me")).json()
                    assert not offline["cloud_available"] and offline["inference"] == "local"
                    assert (await client.post(preview, json=payload)).status_code == 409
                    assert post.call_count == 2

    asyncio.run(scenario())


def test_cancel_before_inference_and_deletion_during_validation() -> None:
    async def scenario() -> None:
        from apps.api import generation

        async with account() as (client, _):
            doc = await upload(client)
            payload = {"temporary": True, "question": "Which version is this?"}
            with patch("apps.api.generation.generate") as work:
                op = (await client.post("messages", json=payload)).json()
                path = "messages/" + op["id"]
                assert (await client.post(path + "/cancel")).json()["status"] == "cancelled"
                task = work.call_args.args[0]
            with patch("packages.rag.answers.complete") as model:
                generation.generate(task)
                model.assert_not_called()
                assert (await client.get(path)).json()["status"] == "cancelled"
            from uuid import UUID

            from sqlalchemy import text

            from packages.rag import answers
            from workers.app import owner_transaction

            with patch("apps.api.generation.generate") as work:
                queued = (await client.post("messages", json=payload)).json()
                item = work.call_args.args[0]
            with owner_transaction(item.owner) as db:
                key = db.scalar(
                    text("SELECT id FROM chunks WHERE version_id=:id"),
                    {"id": UUID(doc["version_id"])},
                )
            await client.delete("documents/" + doc["document_id"])
            generation.advance(
                item, "completed", answers.Answer("private text", [{"chunk_id": key}], {})
            )
            failed = (await client.get("messages/" + queued["id"])).json()
            assert failed["failure_code"] == "source_removed" and not failed["content"]

    asyncio.run(scenario())
