import asyncio
import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from time import perf_counter
from uuid import uuid4

import httpx
import psycopg
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from apps.api import observability as obs
from apps.api.accounts import router
from apps.api.chats import router as chats
from apps.api.contracts import Service
from apps.api.database import settings
from apps.api.documents import router as documents
from apps.api.evaluations import router as evaluations
from apps.api.search import router as search
from apps.api.tokens import router as tokens


@asynccontextmanager
async def lifetime(_: FastAPI) -> AsyncIterator[None]:
    from apps.api.generation import purge

    async def clean() -> None:
        while True:
            purge()
            await asyncio.sleep(60)

    expiry = asyncio.create_task(clean())
    try:
        yield
    finally:
        expiry.cancel()
        with suppress(asyncio.CancelledError):
            await expiry


app = Service(
    title="DocLens",
    version="1.0.0",
    lifespan=lifetime,
    description="Private document libraries, local retrieval, answers with versioned citations and evaluation.",
)
app.include_router(router, prefix="/api/v1")
app.include_router(tokens, prefix="/api/v1")
app.include_router(documents, prefix="/api/v1")
app.include_router(search, prefix="/api/v1")
app.include_router(chats, prefix="/api/v1")
app.include_router(evaluations, prefix="/api/v1")
app.add_middleware(obs.LimitBody)


@app.middleware("http")
async def private_responses(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request.state.request_id = str(uuid4())
    start = perf_counter()
    response: Response
    size = request.headers.get("content-length", "0")
    try:
        if not size.isdecimal() or len(size) > 12:
            response = error(request, 400, "Invalid request size")
        elif int(size) > obs.body_limit(request.url.path):
            response = error(request, 413, "Request exceeds the size limit")
        else:
            response = await call_next(request)
    except Exception as exc:  # noqa: BLE001 - no raw bodies or third-party exception messages
        logging.getLogger(__name__).error(
            "Request failure id=%s type=%s", request.state.request_id, type(exc).__name__
        )
        response = error(request, 500, "Internal server error")
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    obs.record(request, response.status_code, start)
    return response


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    key = settings.metrics_token
    if settings.production and not key:
        raise HTTPException(404, "Not found")
    if key and not secrets.compare_digest(
        request.headers.get("authorization", "").encode(),
        ("Bearer " + key.get_secret_value()).encode(),
    ):
        raise HTTPException(401, "Metrics token required")
    return Response(
        generate_latest(obs.registry),
        headers={"Content-Type": CONTENT_TYPE_LATEST, "Cache-Control": "no-store"},
    )


def error(request: Request, status: int, message: str) -> JSONResponse:
    return JSONResponse(
        {
            "error": {"code": f"http_{status}", "message": message},
            "request_id": request.state.request_id,
        },
        status_code=status,
    )


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default validation output includes raw input, even for passwords.
    return error(request, 422, "Invalid request fields")


@app.exception_handler(HTTPException)
async def request_error(request: Request, exc: HTTPException) -> JSONResponse:
    response = error(request, exc.status_code, exc.detail)
    response.headers.update(exc.headers or {})
    return response


@app.exception_handler(RedisError)
@app.exception_handler(OperationalError)
async def unavailable(request: Request, exc: Exception) -> JSONResponse:
    return error(request, 503, "Service temporarily unavailable")


def postgres_connection() -> bool:
    # A blocking connection in a thread also works on Windows' Proactor event loop.
    with psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user="doclens_app",
        password=settings.app_db_password.get_secret_value(),
        dbname=settings.postgres_db,
        connect_timeout=2,
    ) as conn:
        result = conn.execute("SELECT 1")
        return result.fetchone() == (1,)


async def postgres() -> bool:
    return await asyncio.to_thread(postgres_connection)


async def redis() -> bool:
    async with Redis.from_url(str(settings.redis_url), socket_connect_timeout=2) as client:
        return bool(await client.ping())


async def ollama() -> bool:
    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
        response = await client.get(f"{str(settings.ollama_url).rstrip('/')}/api/version")
        response.raise_for_status()
        return bool(response.json().get("version"))


async def probe(check: Callable[[], Awaitable[bool]]) -> str:
    try:
        async with asyncio.timeout(3):
            if await check():
                return "ok"
    except (OSError, RedisError, psycopg.Error, httpx.HTTPError, ValueError, AttributeError):
        pass
    return "unavailable"


@app.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
async def ready() -> JSONResponse:
    db, cache = await asyncio.gather(probe(postgres), probe(redis))
    healthy = db == cache == "ok"
    return JSONResponse(
        {"status": "ready" if healthy else "unavailable", "postgres": db, "redis": cache},
        status_code=200 if healthy else 503,
    )


@app.get("/health/ollama")
async def model_status() -> dict[str, str]:
    return {"ollama": await probe(ollama)}
