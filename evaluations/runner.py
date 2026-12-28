"""Benchmark the same index and retrieval code as the document assistant."""

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from inspect import getsource
from statistics import mean
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api.database import bind_owner, engine, settings
from evaluations.fixtures import DATA, load
from packages.rag import answers, chunks, evidence, models, search

Row = dict[str, Any]


def configuration() -> Row:
    """Fingerprint only the code and parameters that affect quality, never secrets."""
    digest = hashlib.sha256()
    for module in (answers, chunks, models, search, evidence):
        digest.update(getsource(module).encode())
    return {
        "pipeline_sha256": digest.hexdigest(),
        **{
            key: getattr(settings, key)
            for key in (
                "chunk_tokens",
                "chunk_overlap",
                "semantic_limit",
                "lexical_limit",
                "rerank_limit",
                "evidence_limit",
                "ollama_model",
                "temperature",
                "context_tokens",
                "output_tokens",
            )
        },
    }


@contextmanager
def benchmark_index() -> Iterator[tuple[Session, UUID, Row]]:
    # Nothing is committed. Even a crashed evaluation cannot leave fixture documents in a library.
    with Session(engine) as db:
        owner = uuid4()
        bind_owner(db, owner)
        db.execute(
            text("INSERT INTO users(id,email,password_hash) VALUES (:id,:email,'disabled')"),
            {"id": owner, "email": f"{owner}@fixtures.invalid"},
        )
        corpus, _ = load()
        start = perf_counter()
        rows: list[Row] = []
        for name, body in corpus.items():
            doc, version = uuid4(), uuid4()
            params = {
                "owner": owner,
                "doc": doc,
                "version": version,
                "name": name,
                "body": body,
                "digest": hashlib.sha256(body.encode()).hexdigest(),
            }
            db.execute(
                text(
                    "INSERT INTO documents(id,owner_id,title,active_version_id) VALUES (:doc,:owner,:name,:version)"
                ),
                params,
            )
            db.execute(
                text("""INSERT INTO document_versions(id,owner_id,document_id,revision,sha256,
                    filename,storage_key,format,extracted_text,status)
                    VALUES (:version,:owner,:doc,1,:digest,:name,:name,'md',:body,'ready')"""),
                params,
            )
            for i, p in enumerate(chunks.split([body])):
                rows.append(
                    {
                        "owner": owner,
                        "version": version,
                        "ordinal": i,
                        "content": p.content,
                        "section": p.section,
                        "start": p.start_offset,
                        "end": p.end_offset,
                    }
                )
        before = perf_counter()
        vectors = models.embed([p["content"] for p in rows])
        after = perf_counter()
        for row, vector in zip(rows, vectors, strict=True):
            row["vector"] = json.dumps(vector)
        db.execute(
            text("""INSERT INTO chunks(owner_id,version_id,ordinal,content,section,start_offset,end_offset,embedding)
            VALUES (:owner,:version,:ordinal,:content,:section,:start,:end,CAST(:vector AS vector))"""),
            rows,
        )
        yield (
            db,
            owner,
            {
                "documents": len(corpus),
                "chunks": len(rows),
                "embedding_ms": (after - before) * 1000,
                "index_ms": (perf_counter() - start) * 1000,
                "dataset_sha256": (DATA / "SHA256").read_text().strip(),
            },
        )


def hits(case: Row, items: list[Row]) -> list[int]:
    """Each labeled span earns credit once, including when chunks overlap."""
    ranks = []
    for ref in case["evidence"]:
        rank = next(
            (
                i
                for i, r in enumerate(items, 1)
                if r["filename"] == ref["source"]
                and r["start_offset"] <= ref["start"]
                and r["end_offset"] >= ref["end"]
            ),
            0,
        )
        ranks.append(rank)
    return ranks


def measure(case: Row, result: search.Retrieval) -> Row:
    ranks = hits(case, result.items[:5])
    good = [r for r in ranks if r]
    scores: Row = {
        "recall": len(good) / len(ranks) if ranks else None,
        "precision": len(set(good)) / 5 if len(ranks) >= 5 else None,
        "mrr": 1 / min(good) if good else (0 if ranks else None),
        "retrieval_refusal": int(not result.items) if not ranks else None,
    }
    return {
        "id": case["id"],
        "category": case["category"],
        "question": case["question"],
        "expected_answer": case["expected_answer"],
        "expected_refusal": case["expected_refusal"],
        "expected_sources": [item["source"] for item in case["evidence"]],
        "query": result.query,
        "ranks": ranks,
        "scores": scores,
        "timings": result.timings,
        "sources": [
            {"name": r["filename"], "similarity": r["similarity"], "rerank": r.get("rerank_score")}
            for r in result.candidates[:15]
        ],
    }


def summarize(rows: list[Row]) -> Row:
    metrics = {}
    for key in sorted({k for r in rows for k in r["scores"]}):
        values = [float(r["scores"][key]) for r in rows if r["scores"].get(key) is not None]
        metrics[key] = {
            "value": mean(values) if values else None,
            "n": len(values),
            "sum": sum(values),
        }
    latency = {}
    for key in sorted({k for r in rows for k in r["timings"]}):
        samples = [r["timings"][key] for r in rows if key in r["timings"]]
        latency[key] = {
            "p50": float(np.percentile(samples, 50)),
            "p95": float(np.percentile(samples, 95)),
        }
    return {"count": len(rows), "metrics": metrics, "latency": latency}


def benchmark(
    db: Session,
    owner: UUID,
    pipeline: int,
    split: str,
    threshold: float | None = None,
    generate: bool = False,
    progress: Callable[[int], None] | None = None,
) -> Row:
    corpus, cases = load()
    results: list[Row] = []
    for case in cases:
        if case["split"] != split:
            continue
        if progress:
            progress(len(results))
        start = perf_counter()
        result = search.retrieve(
            db,
            owner,
            case["question"],
            pipeline=pipeline,
            previous=case["previous"],
            threshold=threshold,
        )
        row = measure(case, result)
        if generate:
            packet = answers.prepare(result)
            answer = answers.draft(packet)
            row["timings"]["validated_ms"] = (perf_counter() - start) * 1000
            row["answer"] = answer.text
            row["usage"] = answer.usage
            row["references"] = [
                {
                    "source": c["filename"],
                    "start": c["start_offset"],
                    "end": c["end_offset"],
                    "quote": c["quote"],
                }
                for c in answer.citations
            ]
            labels = case["evidence"]
            refs = row["references"]
            grounded = [
                r["quote"] in answer.text
                and corpus[r["source"]][r["start"] : r["end"]] == r["quote"]
                for r in refs
            ]
            row["scores"].update(
                {
                    "faithfulness": mean(grounded) if refs else None,
                    "citation_accuracy": mean(r in labels for r in refs) if refs else None,
                    "answer_completeness": mean(g in refs for g in labels) if labels else None,
                    "correct_refusal": int(answer.text == answers.REFUSAL) if not labels else None,
                    "answered": int(bool(refs)) if labels else None,
                }
            )
        results.append(row)
    return {
        "pipeline": pipeline,
        "configuration": configuration(),
        "split": split,
        **summarize(results),
        "categories": {
            category: summarize([r for r in results if r["category"] == category])
            for category in sorted({r["category"] for r in results})
        },
        "cases": results,
    }
