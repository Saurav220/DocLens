"""Short transactions separate CPU work from state changes and cancellation."""

import json
import logging
from dataclasses import asdict
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api import storage
from packages.rag import chunks, models
from workers.app import app, owner_transaction

log = logging.getLogger(__name__)
PROGRESS = {
    "uploaded": 0,
    "queued": 5,
    "parsing": 15,
    "chunking": 35,
    "embedding": 55,
    "indexing": 90,
    "ready": 100,
    "cancelled": 0,
    "failed": 0,
}
TERMINAL = {"ready", "failed", "cancelled"}


def update(db: Session, job: UUID, stage: str, code: str | None = None) -> None:
    progress = PROGRESS[stage]
    state = {"stage": stage, "progress": progress, "failure_code": code}
    version = db.scalar(
        text("""UPDATE ingestion_jobs SET stage=:stage,progress=:progress,
        failure_code=:failure_code,history=history || CAST(:history AS jsonb),updated_at=now()
        WHERE id=:job RETURNING version_id"""),
        {**state, "history": json.dumps([state]), "job": job},
    )
    db.execute(
        text("UPDATE document_versions SET status=:stage WHERE id=:version"),
        {"version": version, "stage": stage},
    )


def transition(
    owner: UUID, job: UUID, attempt: int, expected: str, stage: str, code: str | None = None
) -> bool:
    with owner_transaction(owner) as db:
        current = db.scalar(
            text("""SELECT stage FROM ingestion_jobs WHERE id=:job AND attempt=:attempt
            FOR UPDATE"""),
            {"job": job, "attempt": attempt},
        )
        if current != expected:
            return False
        update(db, job, stage, code)
        return True


def ingest(owner_id: str, job_id: str, attempt_no: str) -> None:
    owner, job, attempt = UUID(owner_id), UUID(job_id), int(attempt_no)
    stage = "queued"
    try:
        if not transition(owner, job, attempt, stage, "parsing"):
            return
        stage = "parsing"
        with owner_transaction(owner) as db:
            row = db.execute(
                text("""SELECT v.id,v.format,v.document_id FROM ingestion_jobs j
               JOIN document_versions v ON j.version_id=v.id WHERE j.id=:job"""),
                {"job": job},
            ).one()
        pages = chunks.extract(storage.original(owner, row.id), row.format)
        if not transition(owner, job, attempt, stage, "chunking"):
            return
        stage = "chunking"
        passages = chunks.split(pages, row.format == "pdf")
        if not transition(owner, job, attempt, stage, "embedding"):
            return
        stage = "embedding"
        vectors = []
        for i in range(0, len(passages), 32):
            if i:
                with owner_transaction(owner) as db:
                    if not db.scalar(
                        text("""SELECT 1 FROM ingestion_jobs WHERE id=:job AND
                      attempt=:attempt AND stage='embedding'"""),
                        {"job": job, "attempt": attempt},
                    ):
                        return
            vectors.extend(models.embed([p.content for p in passages[i : i + 32]]))
        if not transition(owner, job, attempt, stage, "indexing"):
            return
        stage = "indexing"
        with owner_transaction(owner) as db:
            if not db.scalar(
                text("""SELECT id FROM documents WHERE id=:id AND deleted_at IS NULL
                FOR UPDATE"""),
                {"id": row.document_id},
            ):
                return
            if not db.scalar(
                text("""SELECT id FROM ingestion_jobs WHERE id=:job AND stage='indexing'
                AND attempt=:attempt FOR UPDATE"""),
                {"job": job, "attempt": attempt},
            ):
                return
            db.execute(
                text("""INSERT INTO chunks(owner_id,version_id,ordinal,content,section,page,
                start_offset,end_offset,embedding) VALUES (:owner,:version,:ordinal,:content,:section,
                :page,:start_offset,:end_offset,CAST(:vector AS vector))"""),
                [
                    {
                        **asdict(p),
                        "owner": owner,
                        "version": row.id,
                        "ordinal": i,
                        "vector": json.dumps(v),
                    }
                    for i, (p, v) in enumerate(zip(passages, vectors, strict=True))
                ],
            )
            db.execute(
                text("""UPDATE document_versions SET extracted_text=:content,pages=CAST(:pages AS jsonb)
                WHERE id=:version"""),
                {
                    "content": "\n\n".join(pages),
                    "pages": json.dumps([len(p) for p in pages]),
                    "version": row.id,
                },
            )
            db.execute(
                text("UPDATE documents SET active_version_id=:version WHERE id=:id"),
                {"id": row.document_id, "version": row.id},
            )
            update(db, job, "ready")
    except Exception as error:  # noqa: BLE001 - worker boundary must persist sanitized job failures
        code = {
            "parsing": "invalid_document",
            "chunking": "chunking_failed",
            "embedding": "embedding_failed",
        }.get(stage, "processing_failed")
        if str(error) in {
            "too_many_pages",
            "no_searchable_text",
            "encrypted_pdf",
            "unsafe_archive",
            "too_many_chunks",
            "parser_limit",
            "invalid_text",
            "invalid_overlap",
        }:
            code = str(error)
        if isinstance(error, FileNotFoundError):
            code = "model_unavailable" if stage != "parsing" else "missing_original"
        log.warning("Ingestion stopped job=%s stage=%s error=%s", job, stage, type(error).__name__)
        try:
            transition(owner, job, attempt, stage, "failed", code)
        except LookupError:
            return


app.task(name="doclens.ingest", acks_late=True)(ingest)
app.task(name="doclens.cleanup", autoretry_for=(OSError,), retry_backoff=True, max_retries=6)(
    storage.cleanup
)
