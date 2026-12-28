import asyncio
import json
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import text

from apps.api.database import settings
from tests.test_accounts import account
from tests.test_versions import upload
from workers.app import owner_transaction


def test_limits_log_privacy_and_metrics(tmp_path: Path) -> None:
    async def exercise() -> None:
        private = "private-" + uuid4().hex
        with patch.object(settings, "log_dir", tmp_path):
            async with account() as (client, info):
                response = await client.post("messages", json={"question": private})
                assert response.status_code == 422 and private not in response.text
                assert response.headers.get("x-request-id") == response.json()["request_id"]
                with patch.object(settings, "batch_bytes", 128):
                    rejected = await client.post(
                        "documents", files={"files": (private + ".txt", b"x" * 200)}
                    )
                    assert rejected.status_code == 413 and private not in rejected.text
                metrics = await client.get("http://test/metrics")
                assert "doclens_requests_total" in metrics.text
                logs = "".join(p.read_text(encoding="utf8") for p in tmp_path.glob("*.jsonl"))
                assert response.headers["x-request-id"] in logs
                for value in (
                    private,
                    info["email"],
                    info["password"],
                    client.headers["X-CSRF-Token"],
                ):
                    assert value not in metrics.text + logs
                for row in logs.splitlines():
                    assert "elapsed_ms" in json.loads(row)
                with patch.object(settings, "request_limit", 1):
                    await client.get("documents")
                    assert (await client.get("documents")).status_code == 429

    asyncio.run(exercise())


def test_maintenance_expires_only_terminal_jobs_and_stale_work(tmp_path: Path) -> None:
    from scripts.maintenance import sweep

    async def exercise() -> None:
        async with account() as (client, _):
            owner = UUID((await client.get("users/me")).json()["id"])
            doc = await upload(client)
            with patch("apps.api.documents.schedule"):
                queued = (
                    await client.post(
                        "documents", files={"files": ("pending.txt", b"Active request")}
                    )
                ).json()["items"][0]
            with patch("apps.api.generation.generate"):
                cid = (await client.post("conversations", json={})).json()["id"]
                op = (
                    await client.post(
                        "messages", json={"question": "question", "conversation_id": cid}
                    )
                ).json()
            with owner_transaction(owner) as db:
                db.execute(text("UPDATE ingestion_jobs SET updated_at=now()-interval '40 days'"))
                db.execute(text("UPDATE messages SET created_at=now()-interval '2 days'"))
            with patch.object(settings, "log_dir", tmp_path):
                old = tmp_path / "requests-2001-01-01.jsonl"
                other = tmp_path / "keep.jsonl"
                old.touch()
                other.touch()
                with patch("scripts.maintenance.ROOT", tmp_path / "backups"):
                    sweep()
                assert not old.exists() and other.exists()
            assert (await client.get("ingestion-jobs/" + doc["job_id"])).status_code == 404
            assert (await client.get("documents/" + doc["document_id"])).json()["active_version_id"]
            assert (await client.get("ingestion-jobs/" + queued["job_id"])).json()[
                "failure_code"
            ] == "interrupted"
            assert (await client.get("messages/" + op["id"])).json()["status"] == "failed"

    asyncio.run(exercise())
