import logging
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Annotated, Literal
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, SecretStr
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import sessions
from apps.api.database import bind_owner, settings, transaction
from apps.api.observability import quota

router = APIRouter()
DB = Annotated[Session, Depends(transaction, scope="function")]
hasher = PasswordHasher()
dummy = hasher.hash(str(uuid4()))


class Credentials(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=256)


class Preferences(BaseModel):
    theme: Literal["system", "light", "dark"] | None = None
    inference: Literal["local", "cloud"] | None = None


class Profile(BaseModel):
    id: UUID
    email: str
    theme: Literal["system", "light", "dark"]
    inference: Literal["local", "cloud"]
    cloud_available: bool


def throttle(request: Request) -> None:
    address = request.client.host if request.client else "unknown"
    key = "auth-rate:" + sessions.digest(address + request.url.path)
    with sessions.cache.pipeline() as pipe:
        pipe.incr(key)
        pipe.expire(key, 60, nx=True)
        count = pipe.execute()[0]
    if count > settings.auth_rate_limit:
        raise HTTPException(429, "Too many attempts", headers={"Retry-After": "60"})


def browser(request: Request, db: DB) -> UUID:
    if request.headers.get("authorization"):
        raise HTTPException(403, "Browser session required")
    owner, version = sessions.identity(request)
    bind_owner(db, owner)
    lock = "FOR SHARE" if request.method == "GET" else "FOR UPDATE"
    if (
        db.scalar(text(f"SELECT session_version FROM users WHERE id=:id {lock}"), {"id": owner})
        != version
    ):
        raise HTTPException(401, "Session revoked")
    quota(request, owner)
    return owner


Owner = Annotated[UUID, Depends(browser)]


@router.post("/auth/register", status_code=201, dependencies=[Depends(throttle)])
def register(body: Credentials, db: DB) -> dict[str, UUID]:
    if not settings.registration_open:
        raise HTTPException(403, "Registration closed")
    owner = uuid4()
    bind_owner(db, owner)
    try:
        db.execute(
            text("INSERT INTO users(id,email,password_hash) VALUES (:id,:email,:pw)"),
            {
                "id": owner,
                "email": body.email.lower(),
                "pw": hasher.hash(body.password.get_secret_value()),
            },
        )
    except IntegrityError:
        raise HTTPException(409, "Unable to register account") from None
    db.execute(text("INSERT INTO user_preferences(owner_id) VALUES (:id)"), {"id": owner})
    return {"id": owner}


def password_matches(encoded: str, password: SecretStr) -> bool:
    try:
        return hasher.verify(encoded, password.get_secret_value())
    except VerifyMismatchError:
        return False


@router.post("/auth/login", dependencies=[Depends(throttle)])
def login(body: Credentials, db: DB, response: Response) -> dict[str, str]:
    failures = "failed-login:" + sessions.digest(body.email.lower())
    attempts = int(sessions.cache.get(failures) or 0)
    if attempts:
        time.sleep(min(0.125 * 2 ** min(attempts - 1, 4), 2))
    owner = db.scalar(text("SELECT public.account_id(:email)"), {"email": body.email.lower()})
    row = None
    if owner:
        bind_owner(db, owner)
        row = db.execute(
            text("SELECT password_hash,session_version FROM users WHERE id=:id FOR SHARE"),
            {"id": owner},
        ).first()
    if not password_matches(row.password_hash if row else dummy, body.password) or not row:
        with sessions.cache.pipeline() as pipe:
            pipe.incr(failures)
            pipe.expire(failures, 900)
            pipe.execute()
        raise HTTPException(401, "Invalid credentials")
    sessions.cache.delete(failures)
    return {"csrf_token": sessions.issue(response, owner, row.session_version)}


@router.get("/users/me")
def profile(owner: Owner, db: DB) -> Profile:
    user = dict(
        db.execute(
            text("""SELECT id,email,theme,inference FROM users JOIN
      user_preferences ON users.id=owner_id WHERE id=:id"""),
            {"id": owner},
        )
        .mappings()
        .one()
    )
    if not settings.cloud_available:
        user["inference"] = "local"
    return Profile.model_validate({**user, "cloud_available": settings.cloud_available})


@router.patch("/users/me")
def preferences(body: Preferences, owner: Owner, db: DB) -> Profile:
    if body.inference == "cloud" and not settings.cloud_available:
        raise HTTPException(409, "Cloud inference is not configured")
    db.execute(
        text("""UPDATE user_preferences SET theme=coalesce(:theme,theme),
      inference=coalesce(:inference,inference) WHERE owner_id=:id"""),
        {**body.model_dump(), "id": owner},
    )
    return profile(owner, db)


@router.post("/auth/logout", status_code=204)
def logout(owner: Owner, request: Request, response: Response) -> None:
    token = request.cookies[sessions.COOKIE]
    epoch = token.split(".")[1]
    sessions.cache.zrem(f"sessions:{owner}:{epoch}", sessions.digest(token))
    response.delete_cookie(sessions.COOKIE, secure=settings.production)


@router.get("/auth/csrf")
def get_csrf(owner: Owner, request: Request) -> dict[str, str]:
    return {"csrf_token": sessions.csrf(request.cookies[sessions.COOKIE])}


@router.post("/auth/logout-all", status_code=204)
def logout_all(owner: Owner, response: Response, db: DB) -> None:
    epoch = db.scalar(
        text("""UPDATE users SET session_version=session_version+1
      WHERE id=:id RETURNING session_version-1"""),
        {"id": owner},
    )
    sessions.cache.delete(f"sessions:{owner}:{epoch}")
    response.delete_cookie(sessions.COOKIE, secure=settings.production)


class Recovery(BaseModel):
    email: EmailStr


class Reset(BaseModel):
    token: SecretStr = Field(max_length=150)
    password: SecretStr = Field(min_length=12, max_length=256)


class DeleteAccount(BaseModel):
    password: SecretStr = Field(max_length=256)
    confirm: Literal[True]


def send_code(address: str, token: str) -> None:
    message = EmailMessage()
    message["From"] = "DocLens <no-reply@doclens.local>"
    message["To"] = address
    message["Subject"] = "Reset your DocLens password"
    message.set_content("Your single-use reset code expires in 15 minutes.\n\n" + token)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=8) as smtp:
            if settings.production:
                smtp.starttls(context=ssl.create_default_context())
            smtp.send_message(message)
    except OSError:
        logging.getLogger(__name__).warning("Password recovery delivery failed")


@router.post("/auth/forgot-password", status_code=202, dependencies=[Depends(throttle)])
def forgot(body: Recovery, db: DB, tasks: BackgroundTasks) -> dict[str, str]:
    email = body.email.lower()
    owner = db.scalar(text("SELECT public.account_id(:email)"), {"email": email})
    if owner:
        bind_owner(db, owner)
        token = f"{owner.hex}.{secrets.token_urlsafe(32)}"
        db.execute(
            text("""UPDATE users SET reset_hash=:digest,reset_until=now()+interval '15 minutes'
           WHERE id=:id"""),
            {"id": owner, "digest": sessions.digest(token)},
        )
        tasks.add_task(send_code, email, token)
    return {"message": "If the account exists, a reset code will be sent."}


@router.post("/auth/reset-password", status_code=204, dependencies=[Depends(throttle)])
def reset(body: Reset, db: DB) -> None:
    token = body.token.get_secret_value()
    try:
        owner = UUID(token.split(".", 1)[0])
    except ValueError:
        raise HTTPException(400, "Invalid or expired code") from None
    bind_owner(db, owner)
    epoch = db.scalar(
        text("""UPDATE users SET password_hash=:pw, session_version=session_version+1,
      reset_hash=NULL,reset_until=NULL WHERE id=:id AND reset_hash=:digest AND reset_until>now()
      RETURNING session_version-1"""),
        {
            "id": owner,
            "digest": sessions.digest(token),
            "pw": hasher.hash(body.password.get_secret_value()),
        },
    )
    if epoch is None:
        raise HTTPException(400, "Invalid or expired code")
    db.execute(
        text("UPDATE api_tokens SET revoked_at=now() WHERE owner_id=:id AND revoked_at IS NULL"),
        {"id": owner},
    )
    sessions.cache.delete(f"sessions:{owner}:{epoch}")


@router.delete("/users/me", status_code=204)
def remove_account(
    body: DeleteAccount, owner: Owner, db: DB, response: Response, tasks: BackgroundTasks
) -> None:
    from apps.api import generation, storage
    from apps.api.documents import remove_files

    row = db.execute(
        text("SELECT password_hash,session_version FROM users WHERE id=:id"), {"id": owner}
    ).one()
    if not password_matches(row.password_hash, body.password):
        raise HTTPException(403, "Confirmation failed")
    versions = list(
        db.scalars(text("SELECT id FROM document_versions WHERE owner_id=:id"), {"id": owner})
    )
    storage.deletion(db, owner, "account", owner, versions)
    generation.purge(owner)
    if versions:
        tasks.add_task(remove_files, owner, versions)
    db.execute(text("DELETE FROM users WHERE id=:id"), {"id": owner})
    sessions.cache.delete(f"sessions:{owner}:{row.session_version}")
    response.delete_cookie(sessions.COOKIE, secure=settings.production)
