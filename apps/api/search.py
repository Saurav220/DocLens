from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from apps.api.accounts import DB
from apps.api.tokens import authorize
from packages.rag.search import MissingScope, retrieve

router = APIRouter()


class Query(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    document_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=500)
    pipeline: int | None = Field(default=None, ge=1, le=4)
    previous_question: str | None = Field(default=None, max_length=4000)


@router.post("/search")
def search(body: Query, request: Request, db: DB) -> dict[str, Any]:
    owner = authorize(request, db, "search:read")
    try:
        result = retrieve(
            db, owner, body.query, body.document_ids, body.pipeline, body.previous_question
        )
    except MissingScope as error:
        raise HTTPException(404, str(error)) from None
    except ValueError:
        raise HTTPException(422, "Enter a question of 1 to 470 tokens") from None
    return {
        "items": result.items,
        "query": result.query,
        "timings": result.timings,
        "pipeline": result.pipeline,
    }
