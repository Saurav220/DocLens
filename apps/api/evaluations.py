"""Run the public development corpus in an isolated, rolled-back evaluation library."""

import json
import logging
import threading
from typing import Any, Literal
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api.accounts import DB
from apps.api.database import settings
from apps.api.operations import PageLimit
from apps.api.tokens import authorize
from evaluations.fixtures import DATA, load
from evaluations.runner import benchmark, benchmark_index
from workers.app import OwnerUnavailable, owner_transaction

router = APIRouter(prefix="/evaluations")
Row = dict[str, Any]
slots = threading.BoundedSemaphore(1)
reports = DATA.parent / "reports"
log = logging.getLogger(__name__)


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pipeline: int = Field(ge=1, le=4)
    generate: bool = False
    dataset_id: UUID | None = None


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Literal[1]


class Cancelled(Exception):
    pass


def dataset(db: Session, owner: UUID) -> UUID:
    ident = uuid5(owner, (DATA / "SHA256").read_text().strip())
    if db.scalar(
        text("SELECT 1 FROM evaluation_datasets WHERE owner_id=:owner AND id=:id"),
        {"owner": owner, "id": ident},
    ):
        return ident
    db.execute(
        text(
            "INSERT INTO evaluation_datasets(owner_id,id,name,revision) VALUES (:owner,:id,'Field operations',1)"
        ),
        {"owner": owner, "id": ident},
    )
    _, cases = load()
    db.execute(
        text("""INSERT INTO evaluation_cases(owner_id,dataset_id,id,category,split,question,expected_answer,evidence,expected_refusal)
        VALUES (:owner,:dataset,:id,:category,:split,:question,:expected_answer,CAST(:evidence AS jsonb),:expected_refusal)"""),
        [
            {
                **c,
                "owner": owner,
                "dataset": ident,
                "id": uuid5(ident, c["id"]),
                "evidence": json.dumps(c["evidence"]),
            }
            for c in cases
            if c["split"] == "development"
        ],
    )
    return ident


def execute(owner: UUID, run: UUID, ds: UUID, opts: Run) -> None:
    params = {"id": run, "o": owner}

    def progress(number: int) -> None:
        with owner_transaction(owner) as db:
            if not db.scalar(
                text("""UPDATE evaluation_runs SET status='running',
              configuration=configuration || jsonb_build_object('progress',CAST(:n AS int))
              WHERE owner_id=:o AND id=:id AND status IN ('queued','running') RETURNING id"""),
                {**params, "n": number},
            ):
                raise Cancelled

    try:
        with slots:
            progress(0)
            with benchmark_index() as (library, user, meta):
                result = benchmark(
                    library,
                    user,
                    opts.pipeline,
                    "development",
                    generate=opts.generate,
                    progress=progress,
                )
            rows = result.pop("cases")
            with owner_transaction(owner) as db:
                if not db.scalar(
                    text("""UPDATE evaluation_runs SET status='completed',
                    configuration=configuration || CAST(:summary AS jsonb)
                    WHERE id=:id AND owner_id=:o AND status='running' RETURNING id"""),
                    {
                        **params,
                        "summary": json.dumps({**result, "index": meta, "progress": len(rows)}),
                    },
                ):
                    return
                db.execute(
                    text("""INSERT INTO evaluation_results(owner_id,dataset_id,run_id,case_id,scores,latency_ms)
                    VALUES(:o,:ds,:id,:case_id,CAST(:scores AS jsonb),:latency)"""),
                    [
                        {
                            **params,
                            "ds": ds,
                            "case_id": uuid5(ds, r["id"]),
                            "scores": json.dumps(r),
                            "latency": round(
                                r["timings"].get("validated_ms", r["timings"]["retrieval_ms"])
                            ),
                        }
                        for r in rows
                    ],
                )
    except (Cancelled, OwnerUnavailable):
        return
    except Exception as exc:  # noqa: BLE001 - record a failure without recording inputs
        log.warning("Evaluation failed run=%s type=%s", run, type(exc).__name__)
        try:
            with owner_transaction(owner) as db:
                db.execute(
                    text("""UPDATE evaluation_runs SET status='failed' WHERE id=:id
                            AND owner_id=:o AND status IN ('queued','running')"""),
                    params,
                )
        except OwnerUnavailable:
            return


@router.post("/datasets", status_code=201)
def register(body: Registration, request: Request, db: DB) -> Row:
    """Register the bundled, labeled development set. This is idempotent for one account."""
    owner = authorize(request, db, "evaluations:write")
    return {
        "id": dataset(db, owner),
        "revision": body.revision,
        "sha256": (DATA / "SHA256").read_text().strip(),
    }


@router.get("/datasets")
def datasets(request: Request, db: DB) -> Row:
    owner = authorize(request, db, "evaluations:read")
    rows = db.execute(
        text("""SELECT d.id,d.name,d.revision,d.created_at,count(c.id) AS cases
        FROM evaluation_datasets d JOIN evaluation_cases c ON d.id=c.dataset_id AND d.owner_id=c.owner_id
        WHERE d.owner_id=:o GROUP BY d.id ORDER BY d.created_at DESC"""),
        {"o": owner},
    ).mappings()
    return {"items": [dict(r) for r in rows]}


@router.get("/reports")
def builtins(request: Request, db: DB) -> Row:
    authorize(request, db, "evaluations:read")
    items = []
    for split in ("development", "heldout"):
        for version in range(1, 5):
            path = reports / f"{split}-v{version}.json"
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf8"))
                items.append({**data, "id": path.stem, "status": "completed", "bundled": True})
    return {"items": items}


@router.post("/runs", status_code=202)
def create(body: Run, request: Request, db: DB, tasks: BackgroundTasks) -> Row:
    owner = authorize(request, db, "evaluations:write")
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,2))"), {"key": str(owner)})
    if db.scalar(
        text("SELECT 1 FROM evaluation_runs WHERE owner_id=:o AND status IN ('queued','running')"),
        {"o": owner},
    ):
        raise HTTPException(409, "An evaluation is already running")
    ds = dataset(db, owner)
    if body.dataset_id and body.dataset_id != ds:
        raise HTTPException(404, "Dataset unavailable")
    ident = uuid4()
    configuration = {
        **body.model_dump(mode="json"),
        "dataset_id": str(ds),
        "threshold": settings.relevance_threshold,
        "split": "development",
        "progress": 0,
    }
    db.execute(
        text("""INSERT INTO evaluation_runs(id,owner_id,dataset_id,configuration,status)
        VALUES (:id,:o,:ds,CAST(:c AS jsonb),'queued')"""),
        {"id": ident, "o": owner, "ds": ds, "c": json.dumps(configuration)},
    )
    tasks.add_task(execute, owner, ident, ds, body)
    return {"id": ident, "status": "queued"}


def find(db: Session, owner: UUID, run: UUID) -> Row:
    row = db.execute(
        text(
            "SELECT id,status,configuration,created_at FROM evaluation_runs WHERE owner_id=:o AND id=:id"
        ),
        {"o": owner, "id": run},
    ).one_or_none()
    if not row:
        raise HTTPException(404, "Evaluation not found")
    return {**row.configuration, "status": row.status, "id": run, "created_at": row.created_at}


@router.get("/runs")
def list_runs(request: Request, db: DB, cursor: UUID | None = None, limit: PageLimit = 50) -> Row:
    owner = authorize(request, db, "evaluations:read")
    rows = db.execute(
        text("""SELECT id,status,configuration,created_at FROM evaluation_runs
      WHERE owner_id=:o AND (CAST(:cursor AS uuid) IS NULL OR (created_at,id)<
      (SELECT created_at,id FROM evaluation_runs WHERE owner_id=:o AND id=:cursor))
      ORDER BY created_at DESC,id DESC LIMIT :amount"""),
        {"o": owner, "cursor": cursor, "amount": limit + 1},
    ).all()
    return {
        "items": [
            {**r.configuration, "id": r.id, "status": r.status, "created_at": r.created_at}
            for r in rows[:limit]
        ],
        "next_cursor": rows[limit - 1].id if len(rows) > limit else None,
    }


@router.get("/runs/{run}")
def detail(run: UUID, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "evaluations:read")
    row = find(db, owner, run)
    rows = list(
        db.scalars(
            text(
                "SELECT scores FROM evaluation_results WHERE owner_id=:o AND run_id=:id ORDER BY scores->>'id'"
            ),
            {"o": owner, "id": run},
        )
    )
    return {**row, "cases": rows}


@router.post("/runs/{run}/cancel")
def cancel(run: UUID, request: Request, db: DB) -> Row:
    owner = authorize(request, db, "evaluations:write")
    find(db, owner, run)
    if not db.scalar(
        text("""UPDATE evaluation_runs SET status='cancelled' WHERE owner_id=:o AND id=:id
                   AND status IN ('queued','running') RETURNING id"""),
        {"o": owner, "id": run},
    ):
        raise HTTPException(409, "This evaluation has finished")
    return {"status": "cancelled"}
