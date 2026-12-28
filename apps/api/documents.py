import hashlib
import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api import operations, storage
from apps.api.accounts import DB
from apps.api.database import settings
from apps.api.tokens import authorize
from workers.app import owner_transaction
from workers.ingestion import TERMINAL, ingest, update

router = APIRouter()
LastEvent = Annotated[int, Header(alias="Last-Event-ID", ge=0)]
FORMATS = {
    "pdf": "application/pdf",
    "txt": "text/plain",
    "md": "text/markdown",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def filename(file: UploadFile) -> str:
    return re.sub(
        r"[\x00-\x1f\x7f<>:\"|?*]", "_", (file.filename or "").replace("\\", "/").split("/")[-1]
    ).strip(" .")[:200]


def rejection(name: str, data: bytes) -> str | None:
    fmt = Path(name).suffix.lower().lstrip(".")
    if fmt not in FORMATS:
        return "unsupported_format"
    if not data:
        return "empty_file"
    if len(data) > settings.upload_bytes:
        return "too_large"
    if fmt == "pdf" and not data.startswith(b"%PDF-"):
        return "invalid_signature"
    if fmt == "docx" and not data.startswith(b"PK\x03\x04"):
        return "invalid_signature"
    if fmt in {"txt", "md"}:
        if b"\0" in data or data.startswith((b"%PDF-", b"PK\x03\x04")):
            return "invalid_text"
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return "invalid_text"
    return None


def schedule(owner: UUID, job: UUID, attempt: int) -> None:
    try:
        operations.dispatch("doclens.ingest", ingest, str(owner), str(job), str(attempt))
    except Exception:  # noqa: BLE001 - broker outages leave a retryable job
        from workers.ingestion import transition

        transition(owner, job, attempt, "queued", "failed", "queue_unavailable")


def upload(
    files: list[UploadFile],
    owner: UUID,
    db: Session,
    request: Request,
    tasks: BackgroundTasks,
    document: UUID | None = None,
) -> dict[str, Any]:
    if not files or len(files) > settings.max_files:
        raise HTTPException(422, "Invalid batch size")
    entries = []
    for file in files:
        raw = file.file.read(settings.upload_bytes + 1)
        entries.append((filename(file), hashlib.sha256(raw).hexdigest()))
        file.file.seek(0)
    fingerprint = hashlib.sha256(json.dumps(entries).encode()).hexdigest()
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:owner,1))"), {"owner": str(owner)}
    )
    if cached := operations.replay(request, db, owner, "upload:" + str(document), fingerprint):
        return cached
    if document:
        if not db.scalar(
            text("SELECT id FROM documents WHERE id=:id AND owner_id=:o FOR UPDATE"),
            {"id": document, "o": owner},
        ):
            raise HTTPException(404, "Document unavailable")
        if db.scalar(
            text("""SELECT 1 FROM document_versions WHERE document_id=:id
            AND status NOT IN ('ready','failed','cancelled')"""),
            {"id": document},
        ):
            raise HTTPException(409, "A replacement is already processing")
    used = db.scalar(
        text("SELECT coalesce(sum(bytes),0) FROM document_versions WHERE owner_id=:o"), {"o": owner}
    )
    items = []
    for file, (name, sha) in zip(files, entries, strict=True):
        data = file.file.read(settings.upload_bytes + 1)
        if reason := rejection(name, data):
            items.append({"filename": name, "status": "rejected", "reason": reason})
            continue
        existing = db.execute(
            text("""SELECT id,document_id FROM document_versions WHERE
            owner_id=:o AND sha256=:hash ORDER BY created_at DESC LIMIT 1"""),
            {"o": owner, "hash": sha},
        ).first()
        if existing:
            items.append(
                {
                    "filename": name,
                    "status": "duplicate",
                    "document_id": str(existing.document_id),
                    "version_id": str(existing.id),
                }
            )
            continue
        if used + len(data) > settings.library_bytes:
            items.append({"filename": name, "status": "rejected", "reason": "quota_exceeded"})
            continue
        used += len(data)
        doc = document or uuid4()
        version, job = uuid4(), uuid4()
        key = storage.save(db, owner, version, data)
        args = {
            "doc": doc,
            "owner": owner,
            "name": name,
            "version": version,
            "job": job,
            "sha": sha,
            "key": key,
            "size": len(data),
            "format": name.rsplit(".", 1)[1].lower(),
        }
        if not document:
            db.execute(
                text("INSERT INTO documents(id,owner_id,title) VALUES (:doc,:owner,:name)"), args
            )
        db.execute(
            text("""INSERT INTO document_versions
          (id,owner_id,document_id,revision,sha256,filename,storage_key,format,bytes,status)
          VALUES (:version,:owner,:doc,(SELECT coalesce(max(revision),0)+1 FROM document_versions
          WHERE document_id=:doc),:sha,:name,:key,:format,:size,'uploaded')"""),
            args,
        )
        db.execute(
            text("""INSERT INTO ingestion_jobs(id,owner_id,version_id,stage)
            VALUES (:job,:owner,:version,'uploaded')"""),
            args,
        )
        update(db, job, "uploaded")
        update(db, job, "queued")
        tasks.add_task(schedule, owner, job, 1)
        items.append(
            {
                "filename": name,
                "status": "queued",
                "document_id": str(doc),
                "version_id": str(version),
                "job_id": str(job),
            }
        )
    return operations.remember(db, {"items": items})


@router.post("/documents", status_code=202)
def create(
    files: list[UploadFile], request: Request, db: DB, tasks: BackgroundTasks
) -> dict[str, Any]:
    return upload(files, authorize(request, db, "documents:write"), db, request, tasks)


@router.post("/documents/{document}/versions", status_code=202)
def replace(
    document: UUID, file: UploadFile, request: Request, db: DB, tasks: BackgroundTasks
) -> dict[str, Any]:
    return upload([file], authorize(request, db, "documents:write"), db, request, tasks, document)


SUMMARY = """SELECT d.id,d.title,d.created_at,d.active_version_id,v.id AS latest_version_id,
    v.status,v.bytes,v.format,v.revision,j.id AS job_id,j.progress,j.failure_code
    FROM documents d LEFT JOIN LATERAL (SELECT * FROM document_versions WHERE document_id=d.id
     ORDER BY revision DESC LIMIT 1) v ON true LEFT JOIN ingestion_jobs j ON j.version_id=v.id
    WHERE d.owner_id=:owner AND d.deleted_at IS NULL"""


@router.get("/documents")
def library(
    request: Request, db: DB, cursor: UUID | None = None, limit: operations.PageLimit = 50
) -> dict[str, Any]:
    owner = authorize(request, db, "documents:read")
    rows = (
        db.execute(
            text(
                SUMMARY
                + """ AND (CAST(:cursor AS uuid) IS NULL OR (d.created_at,d.id)<
                 (SELECT created_at,id FROM documents WHERE id=:cursor AND owner_id=:owner))
        ORDER BY d.created_at DESC,d.id DESC LIMIT :amount"""
            ),
            {"owner": owner, "cursor": cursor, "amount": limit + 1},
        )
        .mappings()
        .all()
    )
    return {
        "items": [dict(r) for r in rows[:limit]],
        "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


@router.get("/documents/{document}")
def detail(document: UUID, request: Request, db: DB) -> dict[str, Any]:
    owner = authorize(request, db, "documents:read")
    row = (
        db.execute(text(SUMMARY + " AND d.id=:id"), {"owner": owner, "id": document})
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "Document unavailable")
    return dict(row)


@router.get("/documents/{document}/versions")
def versions(document: UUID, request: Request, db: DB) -> dict[str, Any]:
    owner = authorize(request, db, "documents:read")
    rows = (
        db.execute(
            text("""SELECT v.id,v.revision,v.filename,v.format,v.status,v.created_at,
      v.bytes,j.id AS job_id,j.failure_code FROM document_versions v LEFT JOIN ingestion_jobs j
      ON j.version_id=v.id WHERE v.owner_id=:o AND v.document_id=:id ORDER BY revision DESC"""),
            {"o": owner, "id": document},
        )
        .mappings()
        .all()
    )
    if not rows:
        raise HTTPException(404, "Document unavailable")
    return {"items": [dict(r) for r in rows]}


@router.get("/documents/{document}/versions/{version}/content", response_model=None)
def content(
    document: UUID, version: UUID, request: Request, db: DB, preview: bool = False
) -> FileResponse | dict[str, Any]:
    owner = authorize(request, db, "documents:read")
    row = db.execute(
        text("""SELECT filename,format,extracted_text,pages FROM document_versions
        WHERE id=:id AND document_id=:doc AND owner_id=:o AND status='ready'"""),
        {"id": version, "doc": document, "o": owner},
    ).first()
    if not row:
        raise HTTPException(404, "Version unavailable")
    if preview:
        return {
            "filename": row.filename,
            "format": row.format,
            "text": row.extracted_text,
            "pages": row.pages,
        }
    return FileResponse(
        storage.original(owner, version),
        media_type=FORMATS[row.format],
        filename=row.filename,
        content_disposition_type="inline" if row.format == "pdf" else "attachment",
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"},
    )


def remove_files(owner: UUID, ids: list[UUID]) -> None:
    operations.dispatch("doclens.cleanup", storage.cleanup, str(owner), ",".join(map(str, ids)))


@router.delete("/documents/{document}", status_code=204)
def delete(document: UUID, request: Request, db: DB, tasks: BackgroundTasks) -> None:
    owner = authorize(request, db, "documents:delete")
    args = {"doc": document, "o": owner}
    if not db.scalar(
        text("SELECT id FROM documents WHERE id=:doc AND owner_id=:o FOR UPDATE"), args
    ):
        raise HTTPException(404, "Document unavailable")
    ids = list(db.scalars(text("SELECT id FROM document_versions WHERE document_id=:doc"), args))
    storage.deletion(db, owner, "document", document, ids)
    from apps.api import generation

    generation.purge(owner, document)
    db.execute(
        text("DELETE FROM request_keys WHERE owner_id=:o AND operation LIKE 'upload:%'"), args
    )
    db.execute(text("DELETE FROM retrieval_runs WHERE owner_id=:o"), args)
    db.execute(text("DELETE FROM documents WHERE id=:doc AND owner_id=:o"), args)
    tasks.add_task(remove_files, owner, ids)


def get_job(db: Session, owner: UUID, job: UUID, lock: bool = False) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """SELECT j.*,v.document_id FROM ingestion_jobs j JOIN document_versions v
       ON v.id=j.version_id WHERE j.id=:id AND j.owner_id=:o"""
                + (" FOR UPDATE OF j" if lock else "")
            ),
            {"id": job, "o": owner},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "Job unavailable")
    return dict(row)


@router.get("/ingestion-jobs/{job}")
def job_status(job: UUID, request: Request, db: DB) -> dict[str, Any]:
    return get_job(db, authorize(request, db, "documents:read"), job)


@router.post("/ingestion-jobs/{job}/cancel")
def cancel(job: UUID, request: Request, db: DB) -> dict[str, str]:
    owner = authorize(request, db, "documents:write")
    if get_job(db, owner, job, True)["stage"] in TERMINAL:
        raise HTTPException(409, "Job has finished")
    update(db, job, "cancelled")
    return {"stage": "cancelled"}


@router.post("/ingestion-jobs/{job}/retry", status_code=202)
def retry(job: UUID, request: Request, db: DB, tasks: BackgroundTasks) -> dict[str, Any]:
    owner = authorize(request, db, "documents:write")
    row = get_job(db, owner, job)
    db.execute(text("SELECT id FROM documents WHERE id=:id FOR UPDATE"), {"id": row["document_id"]})
    row = get_job(db, owner, job, True)
    latest = db.scalar(
        text(
            "SELECT id FROM document_versions WHERE document_id=:id ORDER BY revision DESC LIMIT 1"
        ),
        {"id": row["document_id"]},
    )
    if row["stage"] not in {"failed", "cancelled"} or latest != row["version_id"]:
        raise HTTPException(409, "Only the latest failed or cancelled upload can be retried")
    db.execute(text("UPDATE ingestion_jobs SET attempt=attempt+1 WHERE id=:job"), {"job": job})
    update(db, job, "queued")
    tasks.add_task(schedule, owner, job, row["attempt"] + 1)
    return {"stage": "queued", "job_id": job}


@router.get("/ingestion-jobs/{job}/events")
def events(job: UUID, request: Request, db: DB, last_event_id: LastEvent = 0) -> StreamingResponse:
    owner = authorize(request, db, "documents:read")
    get_job(db, owner, job)

    def generate() -> Iterator[str]:
        sent = last_event_id
        for tick in range(600):
            try:
                with owner_transaction(owner) as connection:
                    data = get_job(connection, owner, job)
            except (LookupError, HTTPException):
                yield operations.event(sent + 1, "unavailable", {})
                return
            for step in data["history"][sent:]:
                sent += 1
                yield operations.event(sent, "progress", step)
            if data["stage"] in TERMINAL:
                return
            if tick % 20 == 0:
                yield ": keepalive\n\n"
            time.sleep(0.5)

    return operations.stream(generate())
