import hashlib
import secrets
import time
from collections.abc import Iterator
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api import generation as gen
from apps.api import operations, sessions, storage
from apps.api.accounts import DB
from apps.api.database import settings
from apps.api.tokens import authorize
from packages.rag import answers, models, search
from workers.app import owner_transaction

router = APIRouter()
Row = dict[str, Any]
Selection = Annotated[list[UUID], Field(min_length=1, max_length=500)]


class Chat(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=150)
    document_ids: Selection | None = None


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: UUID | None = None
    temporary: bool = False
    document_ids: Selection | None = None
    previous_question: str | None = Field(default=None, max_length=4000)
    pipeline: int | None = Field(default=None, ge=1, le=4)
    cloud_consent: str | None = Field(default=None, min_length=64, max_length=64)


class Feedback(BaseModel):
    message_id: UUID
    vote: Literal[-1, 1]


def conversation(db: Session, owner: UUID, cid: UUID) -> Row:
    row = (
        db.execute(
            text(
                """SELECT id,title,scope_mode,last_activity FROM conversations WHERE id=:cid AND owner_id=:o"""
            ),
            {"cid": cid, "o": owner},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "Conversation not found")
    selection = None
    missing = False
    if row["scope_mode"] == "selected":
        values = list(
            db.scalars(
                text("SELECT document_id FROM conversation_documents WHERE conversation_id=:cid"),
                {"cid": cid},
            )
        )
        selection = [v for v in values if v]
        missing = None in values or not selection
    return {**row, "document_ids": selection, "unavailable": missing}


def check_documents(db: Session, owner: UUID, documents: list[UUID] | None) -> None:
    try:
        search.validate_scope(db, owner, documents)
    except search.MissingScope:
        raise HTTPException(404, "Selected document unavailable") from None


def change_scope(db: Session, owner: UUID, cid: UUID, documents: list[UUID] | None) -> None:
    check_documents(db, owner, documents)
    args = {"o": owner, "cid": cid, "mode": "selected" if documents else "library"}
    db.execute(
        text("UPDATE conversations SET scope_mode=:mode WHERE id=:cid AND owner_id=:o"), args
    )
    db.execute(text("DELETE FROM conversation_documents WHERE conversation_id=:cid"), args)
    if documents:
        db.execute(
            text(
                """INSERT INTO conversation_documents(owner_id,conversation_id,document_id) VALUES (:o,:cid,:doc)"""
            ),
            [{**args, "doc": d} for d in set(documents)],
        )


@router.post("/conversations", status_code=201)
def create(body: Chat, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "chat:write")
    cid = uuid4()
    db.execute(
        text("""INSERT INTO conversations(id,owner_id,title,scope_mode)
        VALUES (:id,:owner,:title,'library')"""),
        {"id": cid, "owner": owner, "title": body.title or "New chat"},
    )
    change_scope(db, owner, cid, body.document_ids)
    return conversation(db, owner, cid)


@router.get("/conversations")
def history(
    request: Request, db: DB, cursor: UUID | None = None, limit: operations.PageLimit = 50
) -> Row:
    owner = authorize(request, db, "chat:read")
    rows = (
        db.execute(
            text("""SELECT id,title,last_activity FROM conversations WHERE owner_id=:o AND
        (CAST(:cursor AS uuid) IS NULL OR (last_activity,id)<(SELECT last_activity,id FROM conversations
        WHERE id=:cursor)) ORDER BY last_activity DESC,id DESC LIMIT :amount"""),
            {"o": owner, "cursor": cursor, "amount": limit + 1},
        )
        .mappings()
        .all()
    )
    return {
        "items": [dict(r) for r in rows[:limit]],
        "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


@router.get("/conversations/{cid}")
def detail(cid: UUID, request: Request, db: DB) -> Row:
    return conversation(db, authorize(request, db, "chat:read"), cid)


@router.patch("/conversations/{cid}")
def change(cid: UUID, body: Chat, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "chat:write")
    conversation(db, owner, cid)
    if "document_ids" in body.model_fields_set:
        change_scope(db, owner, cid, body.document_ids)
    if body.title:
        db.execute(
            text("UPDATE conversations SET title=:title WHERE id=:cid"),
            {"title": body.title, "cid": cid},
        )
    return conversation(db, owner, cid)


@router.delete("/conversations/{cid}", status_code=204)
def remove(cid: UUID, request: Request, db: DB) -> None:
    owner = authorize(request, db, "chat:write")
    conversation(db, owner, cid)
    db.execute(
        text("DELETE FROM conversations WHERE id=:id AND owner_id=:o"), {"id": cid, "o": owner}
    )
    db.execute(
        text("DELETE FROM request_keys WHERE owner_id=:o AND operation=:op"),
        {"o": owner, "op": f"message:{cid}"},
    )
    storage.deletion(db, owner, "conversation", cid, [])


@router.get("/conversations/{cid}/messages")
def messages(
    cid: UUID,
    request: Request,
    db: DB,
    cursor: UUID | None = None,
    limit: operations.PageLimit = 50,
) -> Row:
    owner = authorize(request, db, "chat:read")
    conversation(db, owner, cid)
    ids = list(
        db.scalars(
            text("""SELECT id FROM messages WHERE conversation_id=:cid AND owner_id=:o AND
        (CAST(:cursor AS uuid) IS NULL OR (created_at,id)<(SELECT created_at,id FROM messages
        WHERE id=:cursor AND conversation_id=:cid)) ORDER BY created_at DESC,id DESC LIMIT :amount"""),
            {"o": owner, "cid": cid, "cursor": cursor, "amount": limit + 1},
        )
    )
    return {
        "items": [gen.message_info(db, owner, mid) for mid in reversed(ids[:limit])],
        "next_cursor": ids[limit - 1] if len(ids) > limit else None,
    }


def context(body: Question, db: Session, owner: UUID) -> tuple[list[UUID] | None, str | None]:
    if not body.question.strip() or models.count(body.question) > 470:
        raise HTTPException(422, "Enter a question of 1 to 470 tokens")
    if body.temporary and body.conversation_id is None:
        check_documents(db, owner, body.document_ids)
        return body.document_ids, body.previous_question
    if (
        body.temporary
        or not body.conversation_id
        or body.document_ids is not None
        or body.previous_question is not None
    ):
        raise HTTPException(422, "Use a saved conversation or temporary mode")
    chat = conversation(db, owner, body.conversation_id)
    if chat["unavailable"]:
        raise HTTPException(409, "Selected sources were removed. Update the selection to continue.")
    previous = db.scalar(
        text("""SELECT content FROM messages WHERE conversation_id=:cid AND role='user'
         ORDER BY created_at DESC LIMIT 1"""),
        {"cid": body.conversation_id},
    )
    return chat["document_ids"], previous


def consent_key(request: Request, body: Question, nonce: str) -> str:
    # Redis keeps only hashes. A preview is valid for one request in this session.
    raw = (
        request.cookies[sessions.COOKIE]
        + ":"
        + nonce
        + ":"
        + body.model_dump_json(exclude={"cloud_consent"})
    )
    return "preview:" + sessions.digest(raw)


def consume(request: Request, body: Question) -> str | None:
    if not body.cloud_consent:
        return None
    fingerprint = sessions.cache.getdel(consent_key(request, body, body.cloud_consent))
    if not fingerprint:
        raise HTTPException(409, "Cloud preview has expired. Review the request again.")
    return str(fingerprint)


@router.post("/messages/cloud-preview")
def cloud_preview(body: Question, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "chat:write")
    if (
        request.headers.get("authorization")
        or db.scalar(text("SELECT inference FROM user_preferences WHERE owner_id=:o"), {"o": owner})
        != "cloud"
    ):
        raise HTTPException(403, "Enable optional cloud inference in settings first")
    if not settings.cloud_available:
        raise HTTPException(409, "Cloud inference is not configured")
    docs, previous = context(body, db, owner)
    packet = answers.prepare(
        search.retrieve(db, owner, body.question, docs, body.pipeline, previous)
    )
    try:
        fingerprint = answers.cloud_digest(packet)
    except answers.ProviderFailure:
        raise HTTPException(409, "Cloud inference is not configured") from None
    nonce = secrets.token_hex(32)
    sessions.cache.setex(consent_key(request, body, nonce), 300, fingerprint)
    return {
        "provider": settings.cloud_endpoint.host if settings.cloud_endpoint else None,
        "model": settings.cloud_model,
        "prompt": packet.prompt,
        "digest": nonce,
    }


def queued(mid: UUID) -> Row:
    return {"id": str(mid), "status": "pending", "events": f"/api/v1/messages/{mid}/events"}


def submit(
    body: Question,
    owner: UUID,
    request: Request,
    db: Session,
    tasks: BackgroundTasks,
    parent: UUID | None = None,
) -> Row:
    mid = uuid4()
    fingerprint = hashlib.sha256((body.model_dump_json() + str(parent)).encode()).hexdigest()
    cid = body.conversation_id
    if body.cloud_consent and request.headers.get("authorization"):
        raise HTTPException(403, "Browser consent required")
    if cid and (existing := operations.replay(request, db, owner, f"message:{cid}", fingerprint)):
        return existing
    docs, previous = context(body, db, owner)
    if body.temporary:
        key = request.headers.get("Idempotency-Key")
        if key is not None and (not key or len(key) > 128 or not key.isprintable()):
            raise HTTPException(422, "Invalid idempotency key")
        gen.purge()
        with gen.lock:
            for existing_id, record in gen.temporary.items():
                if key and record.key == key and record.owner == owner:
                    if record.fingerprint != fingerprint:
                        raise HTTPException(409, "Idempotency key conflict")
                    return queued(existing_id)
            if sum(item.owner == owner for item in gen.temporary.values()) >= 100:
                raise HTTPException(429, "Close older temporary chats first")
            consent = consume(request, body)
            gen.temporary[mid] = gen.Transient(owner, key, fingerprint)
    else:
        db.execute(text("SELECT id FROM conversations WHERE id=:cid FOR UPDATE"), {"cid": cid})
        if db.scalar(
            text("SELECT 1 FROM messages WHERE conversation_id=:cid AND status='pending'"),
            {"cid": cid},
        ):
            raise HTTPException(409, "An answer is already in progress")
        consent = consume(request, body)
        args = {
            "cid": cid,
            "owner": owner,
            "id": mid,
            "title": body.question.strip()[:80],
            "question": body.question,
        }
        db.execute(
            text("""UPDATE conversations SET last_activity=clock_timestamp(),
            title=CASE WHEN title='New chat' THEN :title ELSE title END WHERE id=:cid"""),
            args,
        )
        if not parent:
            parent = uuid4()
            db.execute(
                text("""INSERT INTO messages (owner_id,conversation_id,id,role,content,status)
                VALUES (:owner,:cid,:parent,'user',:question,'completed')"""),
                {**args, "parent": parent},
            )
        else:
            previous = db.scalar(
                text("""SELECT content FROM messages WHERE conversation_id=:cid AND role='user'
              AND created_at < (SELECT created_at FROM messages WHERE id=:parent) ORDER BY created_at DESC LIMIT 1"""),
                {"cid": cid, "parent": parent},
            )
        db.execute(
            text("""INSERT INTO messages(owner_id,conversation_id,id,role,content,status,parent_message_id)
            VALUES (:owner,:cid,:id,'assistant','','pending',:parent)"""),
            {**args, "parent": parent},
        )
    tasks.add_task(
        gen.generate,
        gen.Work(
            owner,
            mid,
            body.question,
            docs,
            previous,
            body.temporary,
            consent,
            body.pipeline,
        ),
    )
    return operations.remember(db, queued(mid))


@router.post("/messages", status_code=202)
def ask(body: Question, request: Request, db: DB, tasks: BackgroundTasks) -> Row:
    return submit(body, authorize(request, db, "chat:write"), request, db, tasks)


@router.post("/messages/{mid}/regenerate", status_code=202)
def regenerate(mid: UUID, request: Request, db: DB, tasks: BackgroundTasks) -> Row:
    owner = authorize(request, db, "chat:write")
    row = db.execute(
        text("""SELECT p.content,p.id,p.conversation_id FROM messages m JOIN messages p
        ON p.id=m.parent_message_id WHERE m.id=:id AND m.owner_id=:owner AND m.status!='pending'"""),
        {"id": mid, "owner": owner},
    ).first()
    if not row:
        raise HTTPException(404, "Message unavailable")
    return submit(
        Question(question=row.content, conversation_id=row.conversation_id),
        owner,
        request,
        db,
        tasks,
        row.id,
    )


def checked(db: Session, owner: UUID, mid: UUID) -> Row:
    row = gen.message_info(db, owner, mid)
    if row is None:
        raise HTTPException(404, "Message unavailable")
    return row


@router.get("/messages/{mid}")
def get_message(mid: UUID, request: Request, db: DB) -> Row:
    return checked(db, authorize(request, db, "chat:read"), mid)


@router.delete("/messages/{mid}", status_code=204)
def forget(mid: UUID, request: Request, db: DB) -> None:
    owner = authorize(request, db, "chat:write")
    with gen.lock:
        if mid not in gen.temporary or gen.temporary[mid].owner != owner:
            raise HTTPException(404, "Temporary message unavailable")
        del gen.temporary[mid]


@router.post("/messages/{mid}/cancel")
def cancel(mid: UUID, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "chat:write")
    row = checked(db, owner, mid)
    if row["status"] != "pending":
        raise HTTPException(409, "Generation already finished")
    if row.get("temporary"):
        with gen.lock:
            gen.temporary[mid].status = "cancelled"
    else:
        db.execute(
            text("UPDATE messages SET status='cancelled' WHERE id=:id AND status='pending'"),
            {"id": mid},
        )
    return {"status": "cancelled"}


@router.get("/messages/{mid}/citations/{number}")
def citation(mid: UUID, number: int, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "chat:read")
    if request.headers.get("authorization"):
        authorize(request, db, "documents:read")
    row = checked(db, owner, mid)
    for entry in row["citations"]:
        if entry["number"] == number:
            if not entry["available"]:
                raise HTTPException(410, "The source was deleted")
            return dict(entry)
    raise HTTPException(404, "Citation unavailable")


@router.get("/messages/{mid}/diagnostics")
def diagnostics(mid: UUID, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "chat:read")
    if request.headers.get("authorization"):
        authorize(request, db, "documents:read")
    gen.purge()
    with gen.lock:
        record = gen.temporary.get(mid)
        if record and owner == record.owner and record.diagnostics:
            return record.diagnostics
    data = db.scalar(
        text(
            "SELECT diagnostics FROM retrieval_runs WHERE message_id=:id AND owner_id=:o AND expires_at>now()"
        ),
        {"id": mid, "o": owner},
    )
    if not data:
        raise HTTPException(404, "Diagnostics unavailable")
    return dict(data)


@router.post("/feedback")
def feedback(body: Feedback, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "chat:write")
    row = checked(db, owner, body.message_id)
    if row.get("temporary") or row["role"] != "assistant" or row["status"] != "completed":
        raise HTTPException(409, "Feedback requires a saved answer")
    db.execute(
        text("""INSERT INTO message_feedback(owner_id,message_id,vote) VALUES (:o,:id,:vote)
       ON CONFLICT(owner_id,message_id) DO UPDATE SET vote=excluded.vote"""),
        {"id": body.message_id, "o": owner, "vote": body.vote},
    )
    return {"vote": body.vote}


@router.get("/messages/{mid}/events")
def events(
    mid: UUID, request: Request, db: DB, last_event_id: Annotated[int, Header(ge=0)] = 0
) -> StreamingResponse:
    owner = authorize(request, db, "chat:read")
    checked(db, owner, mid)

    def generate() -> Iterator[str]:
        sent = last_event_id
        for tick in range(2400):
            try:
                with owner_transaction(owner) as connection:
                    item = gen.message_info(connection, owner, mid)
            except LookupError:
                item = None
            if not item:
                yield operations.event(sent + 1, "failed", {"failure_code": "unavailable"})
                return
            stages = [s for s in item["stages"] if s not in gen._FINISHED]
            for i, s in enumerate(stages, 1):
                if sent < i:
                    yield operations.event(i, "progress", {"stage": s})
                    sent = i
            if item["status"] != "pending":
                count = len(stages)
                for offset in range(0, len(item["content"]), 80):
                    count += 1
                    if sent < count:
                        yield operations.event(
                            count, "text", {"text": item["content"][offset : offset + 80]}
                        )
                if sent < count + 1:
                    yield operations.event(count + 1, item["status"], item)
                return
            if tick % 40 == 0:
                yield ": keepalive\n\n"
            time.sleep(0.25)

    return operations.stream(generate())
