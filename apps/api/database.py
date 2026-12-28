from collections.abc import Iterator
from uuid import UUID

from sqlalchemy import URL, create_engine, text
from sqlalchemy.orm import Session

from apps.api.settings import Settings

settings = Settings()


def database_url(*, admin: bool = False) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=settings.postgres_user if admin else "doclens_app",
        password=(
            settings.postgres_password if admin else settings.app_db_password
        ).get_secret_value(),
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=settings.postgres_db,
    )


engine = create_engine(
    database_url(),
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={"options": "-c timezone=UTC"},
)


def transaction() -> Iterator[Session]:
    with Session(engine) as db, db.begin():
        yield db


def bind_owner(db: Session, owner: UUID) -> None:
    # Transaction-local context also applies to worker transactions. Never rebind a live unit of work.
    if db.info.setdefault("owner", owner) != owner:
        raise RuntimeError("Owner change within a transaction")
    db.execute(text("SELECT set_config('doclens.owner', :owner, true)"), {"owner": str(owner)})
