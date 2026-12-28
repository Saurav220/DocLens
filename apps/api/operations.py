"""Shared idempotency, dispatch and event-stream primitives."""

import json
from collections.abc import Callable, Iterator
from typing import Annotated, Any
from uuid import UUID

from fastapi import HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api.database import settings

PageLimit = Annotated[int, Query(ge=1, le=100)]


def replay(
    request: Request, db: Session, owner: UUID, operation: str, fingerprint: str
) -> dict[str, Any] | None:
    key = request.headers.get("Idempotency-Key", "")
    if not key:
        return None
    if len(key) > 128 or not key.isprintable():
        raise HTTPException(422, "Invalid idempotency key")
    args = {"owner": owner, "op": operation, "key": key}
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": f"{owner}:{operation}:{key}"},
    )
    row = db.execute(
        text("""SELECT fingerprint,result FROM request_keys WHERE
        owner_id=:owner AND operation=:op AND key=:key"""),
        args,
    ).first()
    if row:
        if row.fingerprint != fingerprint:
            raise HTTPException(409, "This key was already used with different content")
        return dict(row.result)
    db.info["request_key"] = {**args, "fingerprint": fingerprint}
    return None


def remember(db: Session, result: dict[str, Any]) -> dict[str, Any]:
    if data := db.info.pop("request_key", None):
        db.execute(
            text("""INSERT INTO request_keys (owner_id,operation,key,fingerprint,result)
        VALUES (:owner,:op,:key,:fingerprint,CAST(:result AS jsonb))"""),
            {**data, "result": json.dumps(result, default=str)},
        )
    return result


def stream(events: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(
        events,
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


def event(number: int, kind: str, data: object) -> str:
    return f"id: {number}\nevent: {kind}\ndata: {json.dumps(data, default=str)}\n\n"


def dispatch(name: str, fn: Callable[..., None], *args: str) -> None:
    # Only pass opaque identifiers through the broker. Call after transaction commit.
    if settings.jobs_inline:
        fn(*args)
    else:
        from workers.app import app

        app.send_task(name, args=list(args), retry=True, retry_policy={"max_retries": 3})
