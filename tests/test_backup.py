import asyncio
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from psycopg import sql

from apps.api.database import settings
from scripts import backups
from tests.test_accounts import account
from tests.test_versions import upload


def test_backup_roundtrip_and_post_snapshot_deletions(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with account() as (a, _), account() as (b, other):
            owner = UUID((await a.get("users/me")).json()["id"])
            removed = (await b.get("users/me")).json()["id"]
            first = await upload(a)
            second = (
                await a.post("documents", files={"files": ("new.md", b"Kept after restore.")})
            ).json()["items"][0]
            await upload(b)
            chat = (await a.post("conversations", json={})).json()["id"]
            await a.post("api-tokens", json={"label": "token", "scopes": ["documents:read"]})
            dump = backups.snapshot(tmp_path / "snapshots")
            assert (
                settings.postgres_password.get_secret_value()
                not in (dump / "manifest.json").read_text()
            )
            assert "argon2" not in (dump / "users.copy").read_text()
            ledger = settings.storage_dir / "_deletions"
            stale = tmp_path / "old-ledger"
            shutil.copytree(ledger, stale)
            assert (await a.delete("documents/" + first["document_id"])).status_code == 204
            assert (await a.delete("conversations/" + chat)).status_code == 204
            assert (
                await b.request(
                    "DELETE", "users/me", json={"confirm": True, "password": other["password"]}
                )
            ).status_code == 204
            target = "doclens_restore_" + uuid4().hex
            storage = tmp_path / "restored"
            with pytest.raises(ValueError, match="ledger"):
                backups.restore(dump, target, storage, tmp_path / "absent")
            with pytest.raises(ValueError, match="ledger"):
                backups.restore(dump, target, storage, stale)
            uncertain = ledger / "incomplete.pending"
            uncertain.touch()
            try:
                with pytest.raises(ValueError, match="pending"):
                    backups.restore(dump, target, storage, ledger)
            finally:
                uncertain.unlink()
            try:
                backups.restore(dump, target, storage, ledger)
                with backups.connect(target) as conn:
                    assert (
                        conn.execute("SELECT 1 FROM users WHERE id=%s", (removed,)).fetchone()
                        is None
                    )
                    assert (
                        conn.execute("SELECT 1 FROM conversations WHERE id=%s", (chat,)).fetchone()
                        is None
                    )
                    assert conn.execute("SELECT 1 FROM api_tokens").fetchone() is None
                    assert conn.execute(
                        "SELECT id FROM documents WHERE owner_id=%s", (owner,)
                    ).fetchall() == [(UUID(second["document_id"]),)]
                    assert conn.execute(
                        "SELECT 1 FROM chunks WHERE owner_id=%s AND embedding IS NOT NULL", (owner,)
                    ).fetchone()
                assert (
                    storage / owner.hex / UUID(second["version_id"]).hex
                ).read_bytes() == b"Kept after restore."
                assert not (storage / owner.hex / UUID(first["version_id"]).hex).exists()
                assert not (storage / UUID(removed).hex).exists()
                assert (storage / "_deletions" / "identity").is_file()
                with pytest.raises(ValueError, match="existing"):
                    backups.restore(dump, target, storage, ledger)
            finally:
                with backups.connect(autocommit=True) as db:
                    db.execute(
                        sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                            sql.Identifier(target)
                        )
                    )
            (dump / "users.copy").write_text("corrupt")
            with pytest.raises(ValueError, match="checksum"):
                backups.verify(dump)
            metadata = json.loads((dump / "manifest.json").read_text())
            assert metadata["format"] == 1
            now = datetime.now(UTC)
            assert backups.expire(tmp_path / "snapshots", now=now + timedelta(days=29)) == 0
            assert backups.expire(tmp_path / "snapshots", now=now + timedelta(days=31)) == 1
            assert not dump.exists()

    asyncio.run(scenario())
