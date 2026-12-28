"""Expire transient data and recover interrupted jobs using an operator connection."""

import argparse
import json
import time
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from apps.api import storage
from apps.api.database import settings
from scripts.backups import ROOT, connect, expire


def sweep() -> dict[str, int]:
    now = datetime.now(UTC)
    stale = now - timedelta(minutes=settings.stale_minutes)
    counts = {}
    with connect() as db:
        counts["diagnostics"] = db.execute(
            "DELETE FROM retrieval_runs WHERE expires_at<=now()"
        ).rowcount
        counts["completed_jobs"] = db.execute(
            """DELETE FROM ingestion_jobs WHERE stage IN ('ready','cancelled','failed') AND updated_at<%s""",
            (now - timedelta(days=settings.job_days),),
        ).rowcount
        counts["replay_keys"] = db.execute(
            "DELETE FROM request_keys WHERE created_at<%s", (now - timedelta(days=1),)
        ).rowcount
        counts["messages"] = db.execute(
            """UPDATE messages SET status='failed',failure_code='interrupted'
                        WHERE status='pending' AND created_at<%s""",
            (stale,),
        ).rowcount
        counts["runs"] = db.execute(
            """UPDATE evaluation_runs SET status='failed' WHERE status IN ('running','queued')
                                    AND created_at<%s""",
            (now - timedelta(hours=6),),
        ).rowcount
        counts["interrupted_jobs"] = db.execute(
            """WITH failed AS (
          UPDATE ingestion_jobs SET stage='failed',progress=0,failure_code='interrupted',updated_at=now(),
             history=history || '[{"stage":"failed","progress":0,"failure_code":"interrupted"}]'::jsonb
           WHERE updated_at<%s AND stage NOT IN ('failed','ready','cancelled') RETURNING version_id)
           UPDATE document_versions SET status='failed' WHERE id IN(SELECT version_id FROM failed)""",
            (stale,),
        ).rowcount
    counts["logs"] = 0
    for path in settings.log_dir.glob("requests-????-??-??.jsonl"):
        try:
            day = date.fromisoformat(path.stem.removeprefix("requests-"))
        except ValueError:
            continue
        if day <= (now - timedelta(days=settings.log_days)).date():
            path.unlink(missing_ok=True)
            counts["logs"] += 1
    counts["cleanup_retries"] = 0
    for path in (settings.storage_dir / "_deletions").glob("*.json"):
        record = json.loads(path.read_text(encoding="utf8"))
        owner = UUID(record["owner"])
        pending = [
            key for key in record["versions"] if storage.original(owner, UUID(key)).is_file()
        ]
        if pending:
            storage.cleanup(str(owner), ",".join(pending))
            counts["cleanup_retries"] += len(pending)
    counts["backups"] = expire(ROOT)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    options = parser.parse_args()
    while True:
        print(json.dumps(sweep()), flush=True)
        if not options.watch:
            break
        time.sleep(900)
