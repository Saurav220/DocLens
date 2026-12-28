"""Opaque, revocable browser credentials. Redis stores only digests."""

import hashlib
import secrets
from time import time as now_seconds
from uuid import UUID

from fastapi import HTTPException, Request, Response
from redis import Redis

from apps.api.database import settings

cache = Redis.from_url(str(settings.redis_url), decode_responses=True, socket_timeout=3)
COOKIE = "__Host-doclens" if settings.production else "doclens"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf(value: str) -> str:
    return digest("csrf:" + value)


def issue(response: Response, owner: UUID, version: int) -> str:
    now = now_seconds()
    lifetime = settings.session_lifetime_seconds
    token = f"{owner}.{version}.{int((now + lifetime) * 1000)}.{secrets.token_urlsafe(32)}"
    key = f"sessions:{owner}:{version}"
    with cache.pipeline() as pipe:
        pipe.zremrangebyscore(key, "-inf", now)
        pipe.zadd(key, {digest(token): min(now + lifetime, now + settings.session_idle_seconds)})
        pipe.zremrangebyrank(key, 0, -settings.session_limit - 1)
        pipe.expire(key, lifetime)
        pipe.execute()
    response.set_cookie(
        COOKIE,
        token,
        max_age=lifetime,
        httponly=True,
        secure=settings.production,
        samesite="strict",
    )
    return csrf(token)


def identity(request: Request) -> tuple[UUID, int]:
    token = request.cookies.get(COOKIE, "")
    try:
        raw, epoch, deadline, _ = token.split(".", 3)
        owner, version, expires = UUID(raw), int(epoch), int(deadline) / 1000
    except (ValueError, OverflowError):
        raise HTTPException(401, "Login required") from None
    now = now_seconds()
    if expires <= now or not cache.eval(
        """
        local until_time=redis.call('ZSCORE',KEYS[1],ARGV[1])
        if not until_time or tonumber(until_time)<=tonumber(ARGV[2]) then return 0 end
        redis.call('ZADD',KEYS[1],ARGV[3],ARGV[1])
        return 1
    """,
        1,
        f"sessions:{owner}:{version}",
        digest(token),
        now,
        min(now + settings.session_idle_seconds, expires),
    ):
        raise HTTPException(401, "Session expired")
    if request.method not in ("GET", "HEAD") and not secrets.compare_digest(
        request.headers.get("X-CSRF-Token", "").encode(), csrf(token).encode()
    ):
        raise HTTPException(403, "CSRF check failed")
    return owner, version
