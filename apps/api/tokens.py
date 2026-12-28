import secrets
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from apps.api.accounts import DB, Owner, browser
from apps.api.database import bind_owner
from apps.api.observability import quota
from apps.api.sessions import digest

router = APIRouter()

Scope = Literal[
    "documents:read",
    "documents:write",
    "documents:delete",
    "chat:read",
    "chat:write",
    "search:read",
    "evaluations:read",
    "evaluations:write",
]


class TokenRequest(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    scopes: set[Scope] = Field(min_length=1)
    days: int = Field(default=30, ge=1, le=365)


@router.post("/api-tokens", status_code=201)
def issue_token(body: TokenRequest, owner: Owner, db: DB) -> dict[str, object]:
    token = f"dl_{owner}.{secrets.token_urlsafe(32)}"
    row = (
        db.execute(
            text("""INSERT INTO api_tokens(id,owner_id,token_hash,label,scopes,expires_at)
      VALUES (:id,:owner,:digest,:label,:scopes,now()+make_interval(days=>:days))
      RETURNING id,expires_at"""),
            {
                "id": uuid4(),
                "owner": owner,
                "digest": digest(token),
                "label": body.label,
                "scopes": sorted(body.scopes),
                "days": body.days,
            },
        )
        .mappings()
        .one()
    )
    return {**row, "token": token}


@router.get("/api-tokens")
def list_tokens(owner: Owner, db: DB) -> dict[str, object]:
    items = db.execute(
        text("""SELECT id,label,scopes,created_at,expires_at,revoked_at FROM api_tokens
      WHERE owner_id=:owner ORDER BY created_at DESC"""),
        {"owner": owner},
    ).mappings()
    return {"items": [dict(row) for row in items]}


@router.delete("/api-tokens/{token_id}", status_code=204)
def revoke(token_id: UUID, owner: Owner, db: DB) -> None:
    if not db.scalar(
        text("""UPDATE api_tokens SET revoked_at=now()
        WHERE owner_id=:owner AND id=:id RETURNING id"""),
        {"owner": owner, "id": token_id},
    ):
        raise HTTPException(404, "Token not found")


def authorize(request: Request, db: DB, scope: Scope) -> UUID:
    header = request.headers.get("authorization")
    if header is None:
        return browser(request, db)
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.startswith("dl_"):
        raise HTTPException(401, "Invalid token")
    try:
        owner = UUID(token[3:].split(".", 1)[0])
    except ValueError:
        raise HTTPException(401, "Invalid token") from None
    bind_owner(db, owner)
    lock = "FOR SHARE OF u" if request.method == "GET" else "FOR UPDATE OF u"
    scopes = db.scalar(
        text(f"""SELECT t.scopes FROM api_tokens t JOIN users u ON t.owner_id=u.id WHERE t.owner_id=:owner
       AND t.token_hash=:digest AND t.revoked_at IS NULL AND t.expires_at>now() {lock}"""),
        {"owner": owner, "digest": digest(token)},
    )
    if not scopes:
        raise HTTPException(401, "Invalid token")
    if scope not in scopes:
        raise HTTPException(403, "Missing permission")
    quota(request, owner)
    return owner
