from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from apps.api.database import bind_owner, engine
from workers.app import owner_transaction


def create_owner() -> UUID:
    owner = uuid4()
    with Session(engine) as db, db.begin():
        bind_owner(db, owner)
        db.execute(
            text("INSERT INTO users(id,email,password_hash) VALUES (:id,:email,'fixture')"),
            {"id": owner, "email": f"{owner}@example.org"},
        )
    return owner


def test_reused_connection_and_worker_isolation() -> None:
    a, b = create_owner(), create_owner()
    with engine.connect() as conn:
        with Session(conn) as db, db.begin():
            bind_owner(db, a)
            assert db.scalar(text("SELECT current_user")) == "doclens_app"
            assert not db.scalar(
                text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
            )
            assert (
                db.scalar(
                    text("""SELECT count(*) FROM pg_tables WHERE schemaname='public'
                AND rowsecurity AND tableowner<>current_user""")
                )
                == 18
            )
            document = db.scalar(
                text("INSERT INTO documents(owner_id,title) VALUES (:a,'private') RETURNING id"),
                {"a": a},
            )
        with Session(conn) as db, db.begin():
            assert not db.scalar(text("SELECT count(*) FROM documents"))
            bind_owner(db, b)
            assert db.scalar(text("SELECT count(*) FROM users")) == 1
            assert db.scalar(text("SELECT count(*) FROM documents")) == 0
            assert db.scalar(text("DELETE FROM documents RETURNING id")) is None
            with pytest.raises(RuntimeError):
                bind_owner(db, a)
            with pytest.raises(DBAPIError), db.begin_nested():
                db.execute(
                    text("INSERT INTO documents(owner_id,title) VALUES (:a,'foreign')"), {"a": a}
                )
            with pytest.raises(IntegrityError), db.begin_nested():
                db.execute(
                    text("""INSERT INTO document_versions(owner_id,document_id,revision,sha256,filename,storage_key,format,status)
                VALUES (:b,:id,1,'abc','f','key','txt','ready')"""),
                    {"b": b, "id": document},
                )
    with owner_transaction(b) as worker:
        assert (
            worker.scalar(text("SELECT title FROM documents WHERE id=:id"), {"id": document})
            is None
        )
    with owner_transaction(a) as worker:
        assert (
            worker.scalar(text("SELECT title FROM documents WHERE id=:id"), {"id": document})
            == "private"
        )
