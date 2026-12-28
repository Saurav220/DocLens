"""Portable PostgreSQL COPY snapshots. Restore only to a fresh, offline database."""

import argparse
import hashlib
import json
import re
import secrets
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID, uuid4

import psycopg
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from psycopg import sql

from apps.api.database import database_url, settings

# Regenerate search vectors and availability from the canonical columns. Credentials,
# expiring diagnostics, idempotency keys and sessions do not belong in a recovery copy.
TABLES = (
    "users",
    "user_preferences",
    "documents",
    "document_versions",
    "chunks",
    "ingestion_jobs",
    "conversations",
    "conversation_documents",
    "messages",
    "citations",
    "message_feedback",
    "evaluation_datasets",
    "evaluation_cases",
    "evaluation_runs",
    "evaluation_results",
)
ROOT = Path("data/backups")
STAMP = re.compile(r"doclens-\d{8}T\d{6}Z-[a-f0-9]{12}")
Metadata = dict[str, Any]
Conn = psycopg.Connection[tuple[Any, ...]]


def connect(name: str | None = None, *, autocommit: bool = False) -> Conn:
    return psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=name or settings.postgres_db,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        autocommit=autocommit,
    )


def checksum(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def columns(db: Conn, table: str) -> sql.Composed:
    names = db.execute(
        """SELECT column_name FROM information_schema.columns WHERE table_schema='public'
        AND table_name=%s AND is_generated='NEVER' ORDER BY ordinal_position""",
        (table,),
    ).fetchall()
    return sql.SQL(",").join(sql.Identifier(name) for (name,) in names)


def revision(db: Conn) -> str:
    row = db.execute("SELECT version_num FROM alembic_version").fetchone()
    if not row:
        raise ValueError("Missing migration revision")
    return str(row[0])


def originals(db: Conn) -> list[tuple[Path, str]]:
    return [
        (Path(owner.hex) / version.hex, digest)
        for owner, version, digest in db.execute(
            "SELECT owner_id,id,sha256 FROM document_versions WHERE bytes>0"
        )
    ]


def ledger_entries(ledger: Path) -> dict[str, str]:
    """Detect incomplete transfers and uncertain commits before restoring any data."""
    if not ledger.is_dir() or ledger.is_symlink() or ledger.is_junction():
        raise ValueError("Missing or incorrect live deletion ledger")
    entries = {}
    for item in ledger.iterdir():
        if item.suffix == ".pending":
            raise ValueError("Reconcile pending deletion ledger records before restoring")
        if (
            not item.is_file()
            or item.is_symlink()
            or (item.name != "identity" and not re.fullmatch(r"\d+-[a-f0-9]{32}\.json", item.name))
        ):
            raise ValueError("Unexpected deletion ledger entry")
        entries[item.name] = checksum(item)
    if "identity" not in entries:
        raise ValueError("Missing deletion ledger identity")
    return entries


def check_ledger(ledger: Path, meta: Metadata) -> dict[str, str]:
    entries = ledger_entries(ledger)
    if (ledger / "identity").read_text(encoding="ascii") != meta["ledger"]:
        raise ValueError("Missing or incorrect live deletion ledger")
    required = dict(meta.get("ledger_at_creation", {}))
    live = settings.storage_dir / "_deletions"
    if live.exists() and live.resolve() != ledger.resolve():
        current = ledger_entries(live)
        if current["identity"] == entries["identity"]:
            required.update(current)
    if not required.items() <= entries.items():
        raise ValueError("Incomplete or stale deletion ledger")
    return entries


def snapshot(root: Path = ROOT) -> Path:
    root = root.resolve()
    if root.is_relative_to(settings.storage_dir.resolve()):
        raise ValueError("Store backups outside the file volume")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    ledger = settings.storage_dir / "_deletions"
    ledger.mkdir(parents=True, exist_ok=True, mode=0o700)
    identity = ledger / "identity"
    if not identity.exists():
        with identity.open("x", encoding="ascii") as f:
            f.write(uuid4().hex)
    now = datetime.now(UTC)
    path = root / ("doclens-" + now.strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:12])
    safe_config = {
        field: getattr(settings, field)
        for field in (
            "chunk_tokens",
            "chunk_overlap",
            "pipeline_version",
            "relevance_threshold",
            "ollama_model",
            "context_tokens",
            "output_tokens",
            "semantic_limit",
            "lexical_limit",
            "rerank_limit",
            "evidence_limit",
        )
    }
    files: dict[str, str] = {}
    with TemporaryDirectory(dir=root) as tmp, connect() as db:
        folder = Path(tmp)
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        schema = revision(db)
        for table in TABLES:
            name = table + ".copy"
            query: sql.SQL | sql.Composed = sql.SQL("COPY {} ({}) TO STDOUT").format(
                sql.Identifier(table), columns(db, table)
            )
            if table == "users":
                query = sql.SQL("""COPY (SELECT id,email,'disabled'::text,0::bigint,NULL::text,
                     NULL::timestamptz,created_at FROM users) TO STDOUT""")
            with (folder / name).open("xb") as f, db.cursor() as cur, cur.copy(query) as copy:
                for block in copy:
                    f.write(block)
            files[name] = checksum(folder / name)
        for rel, digest in originals(db):
            target = folder / "files" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(settings.storage_dir / rel, target)
            if checksum(target) != digest:
                raise ValueError("Original file checksum mismatch")
            files[("files" / rel).as_posix()] = digest
        manifest = {
            "format": 1,
            "created_at": now.isoformat(),
            "revision": schema,
            "configuration": safe_config,
            "ledger": identity.read_text(encoding="ascii"),
            "ledger_at_creation": ledger_entries(ledger),
            "files": files,
        }
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
        folder.rename(path)
    return path


def verify(path: Path) -> Metadata:
    manifest: Metadata = json.loads((path / "manifest.json").read_text(encoding="utf8"))
    if manifest.get("format") != 1:
        raise ValueError("Unknown snapshot format")
    required = {t + ".copy" for t in TABLES}
    if not required.issubset(manifest["files"]):
        raise ValueError("Incomplete snapshot")
    for name, expected in manifest["files"].items():
        if name not in required and not re.fullmatch(r"files/[a-f0-9]{32}/[a-f0-9]{32}", name):
            raise ValueError("Invalid snapshot member")
        source = path / name
        if (
            not source.resolve().is_relative_to(path.resolve())
            or source.is_symlink()
            or checksum(source) != expected
        ):
            raise ValueError("Snapshot checksum mismatch")
    return manifest


def replay(db: Conn, ledger: Path) -> None:
    # Applying all recorded UUIDs is idempotent and avoids clock skew at snapshot time.
    # An uncertain commit must be reconciled before any data is made accessible.
    if any(ledger.glob("*.pending")):
        raise ValueError("Reconcile pending deletion ledger records before restoring")
    for file in ledger.glob("*.json"):
        event = json.loads(file.read_text(encoding="utf8"))
        owner, key = UUID(event["owner"]), UUID(event["id"])
        if event["kind"] == "account" and key == owner:
            db.execute("DELETE FROM users WHERE id=%s", (owner,))
        elif event["kind"] in {"document", "conversation"}:
            table = {"document": "documents", "conversation": "conversations"}[event["kind"]]
            db.execute(
                sql.SQL("DELETE FROM {} WHERE owner_id=%s AND id=%s").format(sql.Identifier(table)),
                (owner, key),
            )
        else:
            raise ValueError("Unrecognized deletion ledger record")


def restore(path: Path, target: str, storage: Path, ledger: Path) -> None:
    if (
        not re.fullmatch(r"doclens_restore_[a-z0-9_]{1,42}", target)
        or target == settings.postgres_db
    ):
        raise ValueError("Choose a fresh doclens_restore_ database name")
    if storage.exists() or storage.resolve().is_relative_to(path.resolve()):
        raise ValueError("Cannot use an existing path or the backup directory")
    meta = verify(path)
    baseline = check_ledger(ledger, meta)
    with connect(autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = database_url(admin=True).set(database=target)
    command.upgrade(cfg, "head")
    storage.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=storage.parent) as tmp:
        folder = Path(tmp)
        with connect(target) as db:
            if revision(db) != meta["revision"]:
                raise ValueError("Restore with the same migration revision, then migrate")
            for table in TABLES:
                query = sql.SQL("COPY {} ({}) FROM STDIN").format(
                    sql.Identifier(table), columns(db, table)
                )
                with (
                    (path / (table + ".copy")).open("rb") as source,
                    db.cursor() as cur,
                    cur.copy(query) as copy,
                ):
                    while part := source.read(1024 * 1024):
                        copy.write(part)
            replay(db, ledger)
            db.execute(
                "UPDATE users SET password_hash=%s,session_version=%s,reset_hash=NULL,reset_until=NULL",
                (PasswordHasher().hash(secrets.token_urlsafe(48)), secrets.randbits(62)),
            )
            db.execute("UPDATE user_preferences SET inference='local'")
            db.execute(
                "UPDATE messages SET status='failed',failure_code='restored' WHERE status='pending'"
            )
            db.execute(
                "UPDATE evaluation_runs SET status='failed' WHERE status IN ('queued','running')"
            )
            db.execute("""UPDATE ingestion_jobs SET stage='failed',failure_code='restored',progress=0
                        WHERE stage NOT IN ('ready','cancelled','failed')""")
            db.execute(
                """UPDATE document_versions SET status='failed' WHERE status NOT IN ('ready','cancelled','failed')"""
            )
            for rel, digest in originals(db):
                original = path / "files" / rel
                dest = folder / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original, dest)
                if checksum(dest) != digest:
                    raise ValueError("Restored file checksum mismatch")
            copied = folder / "_deletions"
            shutil.copytree(ledger, copied, symlinks=True)
            if ledger_entries(copied) != baseline or check_ledger(ledger, meta) != baseline:
                raise ValueError(
                    "The deletion ledger changed during restore. Stop writes and retry."
                )
            db.execute("SET CONSTRAINTS ALL IMMEDIATE")
        folder.rename(storage)


def expire(root: Path, *, now: datetime | None = None) -> int:
    count = 0
    cutoff = (now or datetime.now(UTC)) - timedelta(days=30)
    for directory in root.glob("doclens-*"):
        if (
            not STAMP.fullmatch(directory.name)
            or directory.is_symlink()
            or directory.is_junction()
            or directory.resolve().parent != root.resolve()
            or not (directory / "manifest.json").is_file()
        ):
            continue
        meta = json.loads((directory / "manifest.json").read_text(encoding="utf8"))
        if meta.get("format") == 1 and datetime.fromisoformat(meta["created_at"]) < cutoff:
            shutil.rmtree(directory)
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("create", "expire"):
        sub.add_parser(action).add_argument("--root", type=Path, default=ROOT)
    sub.add_parser("verify").add_argument("path", type=Path)
    recovery = sub.add_parser("restore")
    recovery.add_argument("path", type=Path)
    recovery.add_argument("--database", required=True)
    recovery.add_argument("--storage", required=True, type=Path)
    recovery.add_argument("--ledger", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "create":
        print(snapshot(args.root))
        print("Expired", expire(args.root))
    elif args.action == "verify":
        print("Verified snapshot from", verify(args.path)["created_at"])
    elif args.action == "expire":
        print("Expired", expire(args.root))
    else:
        restore(args.path, args.database, args.storage, args.ledger)
        print(
            "Restored offline. Check the restored data, switch volumes and reset passwords before use."
        )


if __name__ == "__main__":
    main()
