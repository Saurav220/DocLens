"""Generation state and delivery. Never put private text in the task broker."""

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api import observability as obs
from apps.api.database import settings
from packages.rag import answers, search
from workers.app import OwnerUnavailable, owner_transaction

Row = dict[str, Any]
log = logging.getLogger(__name__)
_FINISHED = {"completed", "failed", "cancelled"}
capacity = threading.BoundedSemaphore(settings.generation_concurrency)


@dataclass(frozen=True)
class Work:
    owner: UUID
    message: UUID
    question: str
    documents: list[UUID] | None
    previous: str | None
    temporary: bool = False
    consent: str | None = None
    pipeline: int | None = None


@dataclass
class Transient:
    owner: UUID
    key: str | None
    fingerprint: str
    expires: float = field(default_factory=lambda: time.monotonic() + 1800)
    content: str = ""
    status: str = "pending"
    stages: list[str] = field(default_factory=list)
    failure_code: str | None = None
    citations: list[Row] = field(default_factory=list)
    diagnostics: Row = field(default_factory=dict)


# Deliberately process-local: no temporary questions, events or answers on durable media.
temporary: dict[UUID, Transient] = {}
lock = threading.RLock()


def purge(owner: UUID | None = None, document: UUID | None = None) -> None:
    with lock:
        for key, record in list(temporary.items()):
            if record.expires <= time.monotonic() or (owner == record.owner and document is None):
                del temporary[key]
            elif owner == record.owner:
                record.diagnostics = {}
                for c in record.citations:
                    if c["document_id"] == document:
                        number = c["number"]
                        c.clear()
                        c.update(number=number, available=False)


class Stopped(Exception):
    pass


def advance(
    work: Work,
    stage: str,
    answer: answers.Answer | None = None,
    diagnostics: Row | None = None,
    failure: str | None = None,
) -> None:
    owner, mid = work.owner, work.message
    status = stage if stage in _FINISHED else "pending"
    with owner_transaction(owner) as db:
        # A deleted uncited candidate must not be resurrected in diagnostics.
        if answer:
            cited = {row["chunk_id"] for row in answer.citations}
            inspected = {row["chunk_id"] for row in (diagnostics or {}).get("candidates", [])}
            keys = cited | inspected
            visible = (
                set(
                    db.scalars(
                        text(
                            "SELECT id FROM chunks WHERE id=ANY(CAST(:ids AS uuid[])) AND owner_id=:o FOR KEY SHARE"
                        ),
                        {"ids": list(keys), "o": owner},
                    )
                )
                if keys
                else set()
            )
            if not inspected.issubset(visible):
                diagnostics = None
            if not cited.issubset(visible):
                stage = status = "failed"
                answer = None
                failure = "source_removed"
        if work.temporary:
            with lock:
                transient = temporary.get(mid)
                if (
                    not transient
                    or transient.status != "pending"
                    or transient.expires <= time.monotonic()
                ):
                    raise Stopped
                transient.stages.append(stage)
                transient.status = status
                transient.failure_code = failure
                if answer:
                    transient.content = answer.text
                    transient.citations = answer.citations
                    transient.diagnostics = diagnostics or {}
            return
        updated = db.scalar(
            text("""UPDATE messages SET stages=array_append(stages,:stage),status=:status,
           failure_code=:failure,content=:content WHERE id=:id AND owner_id=:o AND status='pending' RETURNING id"""),
            {
                "id": mid,
                "o": owner,
                "stage": stage,
                "status": status,
                "failure": failure,
                "content": answer.text if answer else "",
            },
        )
        if not updated:
            raise Stopped
        if not answer:
            return
        for citation in answer.citations:
            db.execute(
                text("""INSERT INTO citations(owner_id,message_id,reference_number,chunk_id,start_offset,end_offset)
                VALUES (:o,:mid,:number,:chunk_id,:start_offset,:end_offset)"""),
                {**citation, "o": owner, "mid": mid},
            )
        if diagnostics:
            db.execute(
                text("""INSERT INTO retrieval_runs(owner_id,message_id,rewritten_query,diagnostics,expires_at)
               VALUES (:o,:mid,:query,CAST(:details AS jsonb),now()+make_interval(days=>:days))"""),
                {
                    "o": owner,
                    "mid": mid,
                    "query": diagnostics["query"],
                    "details": json.dumps(diagnostics, default=str),
                    "days": settings.diagnostic_days,
                },
            )


def generate(work: Work) -> None:
    started = time.perf_counter()
    try:
        advance(work, "understanding")
        with capacity:
            advance(work, "searching")
            version = work.pipeline or settings.pipeline_version
            if version >= 3:
                advance(work, "reranking")
            consent_valid = True
            with owner_transaction(work.owner) as db:
                result = search.retrieve(
                    db, work.owner, work.question, work.documents, version, work.previous
                )
                packet = answers.prepare(result)
                if work.consent is not None:
                    allowed = db.scalar(
                        text("SELECT inference FROM user_preferences WHERE owner_id=:id"),
                        {"id": work.owner},
                    )
                    consent_valid = allowed == "cloud" and work.consent == answers.cloud_digest(
                        packet
                    )
            if not consent_valid:
                advance(work, "failed", failure="consent_expired")
                return
            advance(work, "generating")
            answer = answers.draft(
                packet, work.consent is not None, lambda: advance(work, "validating")
            )
            if not answer.usage.get("attempts", 1):
                advance(work, "validating")
            elapsed = (time.perf_counter() - started) * 1000
            details = {
                "query": result.query,
                "pipeline": version,
                "candidates": result.candidates,
                "timings": {**result.timings, "validated_ms": elapsed},
                "usage": answer.usage,
            }
            advance(work, "completed", answer, details)
            obs.generation.labels(str(version)).observe(elapsed / 1000)
    except (Stopped, OwnerUnavailable):
        return
    except Exception as exc:  # noqa: BLE001 - no inference inputs or provider errors in logs
        log.warning("Generation stopped message=%s type=%s", work.message, type(exc).__name__)
        reason = (
            "inference_unavailable"
            if isinstance(exc, answers.ProviderFailure)
            else "generation_failed"
        )
        if isinstance(exc, search.MissingScope):
            reason = "source_removed"
        obs.failures.labels(reason).inc()
        try:
            advance(work, "failed", failure=reason)
        except (Stopped, OwnerUnavailable):
            return


def message_info(db: Session, owner: UUID, mid: UUID) -> Row | None:
    purge()
    with lock:
        if transient := temporary.get(mid):
            if transient.owner != owner:
                return None
            return {
                "id": mid,
                "status": transient.status,
                "content": transient.content,
                "role": "assistant",
                "stages": list(transient.stages),
                "failure_code": transient.failure_code,
                "citations": [c.copy() for c in transient.citations],
                "temporary": True,
            }
    row = (
        db.execute(
            text("""SELECT m.id,m.conversation_id,m.role,m.content,m.status,m.stages,m.failure_code,
        m.created_at,m.parent_message_id,f.vote FROM messages m LEFT JOIN message_feedback f ON f.message_id=m.id
        WHERE m.id=:id AND m.owner_id=:owner"""),
            {"id": mid, "owner": owner},
        )
        .mappings()
        .first()
    )
    if not row:
        return None
    citations = db.execute(
        text("""SELECT r.reference_number AS number,r.available,r.start_offset,r.end_offset,
       c.id AS chunk_id,v.id AS version_id,v.document_id,v.filename,v.format,v.revision,c.page,c.section,
       substring(v.extracted_text FROM r.start_offset+1 FOR r.end_offset-r.start_offset) AS quote
       FROM citations r LEFT JOIN chunks c ON r.chunk_id=c.id LEFT JOIN document_versions v
       ON v.id=c.version_id WHERE r.owner_id=:owner AND r.message_id=:id ORDER BY r.reference_number"""),
        {"id": mid, "owner": owner},
    )
    return {**row, "citations": [dict(item) for item in citations.mappings()]}
