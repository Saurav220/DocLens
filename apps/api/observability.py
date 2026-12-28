"""Only bounded route templates, status, timing and random request IDs leave this module."""

import json
import logging
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException, Request
from prometheus_client import CollectorRegistry, Counter, Histogram
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from apps.api import sessions
from apps.api.database import settings

registry = CollectorRegistry()
requests = Counter(
    "doclens_requests", "API responses", ["method", "route", "status"], registry=registry
)
duration = Histogram(
    "doclens_http_seconds", "Time until response headers", ["route"], registry=registry
)
generation = Histogram(
    "doclens_answer_seconds",
    "Elapsed time to validated answer",
    ["pipeline"],
    buckets=(0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300),
    registry=registry,
)
failures = Counter("doclens_answer_failures", "Generation failures", ["reason"], registry=registry)
log = logging.getLogger(__name__)


def record(request: Request, status: int, started: float) -> None:
    elapsed = perf_counter() - started
    route = getattr(request.scope.get("route"), "path", "unknown")
    method = (
        request.method
        if request.method in ("POST", "GET", "DELETE", "PATCH", "HEAD", "OPTIONS", "PUT")
        else "other"
    )
    requests.labels(method, route, str(status)).inc()
    duration.labels(route).observe(elapsed)
    if not request.url.path.startswith("/api/"):
        return
    now = datetime.now(UTC)
    event = {
        "timestamp": now.isoformat(),
        "method": method,
        "route": route,
        "status": status,
        "request_id": request.state.request_id,
        "elapsed_ms": round(elapsed * 1000, 2),
    }
    try:
        settings.log_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (settings.log_dir / f"requests-{now.date()}.jsonl").open(
            "a", encoding="utf8"
        ) as output:
            output.write(json.dumps(event) + "\n")
    except OSError:
        log.warning("Request logging unavailable")


def quota(request: Request, owner: UUID) -> None:
    if getattr(request.state, "counted", False):
        return
    request.state.counted = True
    key = f"request-rate:{owner}"
    with sessions.cache.pipeline() as pipe:
        pipe.incr(key)
        pipe.expire(key, 60, nx=True)
        count = pipe.execute()[0]
    if count > settings.request_limit:
        raise HTTPException(429, "Request limit reached", headers={"Retry-After": "60"})


def body_limit(path: str) -> int:
    return settings.batch_bytes if path.startswith("/api/v1/documents") else 128 * 1024


class LimitBody:
    """Also count actual bytes on streaming uploads without a Content-Length header."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = body_limit(scope["path"])
        size = 0

        async def bounded() -> Message:
            nonlocal size
            part = await receive()
            size += len(part.get("body", b""))
            if size > limit:
                raise HTTPException(413, "Request exceeds the size limit")
            return part

        await self.app(scope, bounded, send)
