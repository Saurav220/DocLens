"""Local original-file store. Storage keys never contain untrusted filenames."""

import json
import os
import time
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import event
from sqlalchemy.orm import Session

from apps.api.database import settings


def original(owner: UUID, version: UUID) -> Path:
    return settings.storage_dir / owner.hex / version.hex


def save(db: Session, owner: UUID, version: UUID, raw: bytes) -> str:
    path = original(owner, version)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        event.listen(db, "after_rollback", lambda _: path.unlink(missing_ok=True), once=True)
        file.write(raw)
    return f"{owner.hex}/{version.hex}"


def deletion(db: Session, owner: UUID, kind: str, key: UUID, versions: list[UUID]) -> None:
    """Keep deletion markers outside snapshot contents and clean originals post-commit."""
    ledger = settings.storage_dir / "_deletions"
    ledger.mkdir(parents=True, exist_ok=True)
    record = ledger / f"{time.time_ns()}-{uuid4().hex}.json"
    item = {
        "owner": str(owner),
        "kind": kind,
        "id": str(key),
        "versions": [str(x) for x in versions],
    }
    tmp = record.with_suffix(".pending")
    with tmp.open("x") as out:
        json.dump(item, out)
        out.flush()
        os.fsync(out.fileno())
    event.listen(db, "after_rollback", lambda _: tmp.unlink(missing_ok=True), once=True)
    event.listen(db, "after_commit", lambda _: tmp.replace(record), once=True)


def cleanup(owner_id: str, ids: str) -> None:
    owner = UUID(owner_id)
    for version in ids.split(","):
        if version:
            original(owner, UUID(version)).unlink(missing_ok=True)
    try:
        (settings.storage_dir / owner.hex).rmdir()
    except OSError:
        pass
