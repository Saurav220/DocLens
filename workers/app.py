from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from celery import Celery  # type: ignore[import-untyped]
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api.database import bind_owner, engine, settings

app = Celery("doclens", broker=str(settings.redis_url), include=["workers.ingestion"])
app.conf.update(accept_content=["json"], task_serializer="json", task_ignore_result=True)


class OwnerUnavailable(LookupError):
    """The account was deleted before a queued operation could run."""


@contextmanager
def owner_transaction(owner: UUID) -> Iterator[Session]:
    """Accept only the owner ID attached by an authenticated task producer."""
    with Session(engine) as db, db.begin():
        bind_owner(db, owner)
        if not db.scalar(text("SELECT id FROM users WHERE id=:owner FOR SHARE"), {"owner": owner}):
            raise OwnerUnavailable("Account unavailable")
        yield db
