"""Owner-scoped retrieval. Every search method uses the same active-version join."""

import json
import re
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from apps.api.database import settings
from packages.rag import models
from packages.rag.evidence import focus


@dataclass
class Retrieval:
    query: str
    candidates: list[dict[str, Any]]
    items: list[dict[str, Any]]
    timings: dict[str, float]
    pipeline: int


class MissingScope(ValueError):
    pass


def validate_scope(db: Session, owner: UUID, documents: list[UUID] | None) -> None:
    if documents is None:
        return
    if not documents:
        raise MissingScope("Select an available document")
    amount = db.scalar(
        text("""SELECT count(*) FROM documents WHERE owner_id=:o AND
      id=ANY(CAST(:ids AS uuid[])) AND deleted_at IS NULL"""),
        {"o": owner, "ids": documents},
    )
    if amount != len(set(documents)):
        raise MissingScope("A selected document is unavailable")


def rewrite(question: str, previous: str | None) -> str:
    """Carry the subject into elliptical questions, never the prior request itself."""
    query = question.strip()
    if not previous or not re.search(
        r"\b(its?|their|they|them|there|those|this|that|these|he|she|his|her)\b|^(and |what about|how about)",
        query,
        re.IGNORECASE,
    ):
        return query
    phrases = re.findall(r"\bthe [\w-]+(?: [\w-]+){0,6}", previous, re.IGNORECASE)
    if phrases:
        topic = re.split(
            r"\s+(?:is|are|was|were|do|does|can|near|at|by|to|for|on|in|from|free|leave|start|close|open|cost)\b",
            phrases[-1],
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
    else:
        names = re.findall(r"(?<!^)\b[A-Z][\w-]*(?: [A-Z][\w-]*)*", previous)
        if not names:
            return query
        topic = names[-1]
    if topic.lower() in {"the", "it", "them", "this", "that"}:
        return query
    resolved = re.sub(r"\b(it|they|them|he|she)\b", lambda _: topic, query, flags=re.IGNORECASE)
    if resolved == query:
        resolved = f"Regarding {topic}, {query}"
    return resolved if models.count(resolved) <= 470 else query


COLUMNS = """SELECT c.id AS chunk_id, d.id AS document_id,v.id AS version_id, v.filename,
    v.revision,v.format,c.content,c.section,c.page,c.start_offset,c.end_offset,
    1-(c.embedding <=> CAST(:vector AS vector)) AS similarity"""
SCOPED = """ FROM chunks c JOIN document_versions v ON v.id=c.version_id
    JOIN documents d ON d.active_version_id=v.id
    WHERE c.owner_id=:owner AND d.owner_id=:owner AND d.deleted_at IS NULL
    AND (CAST(:ids AS uuid[]) IS NULL OR d.id=ANY(CAST(:ids AS uuid[])))
    AND c.embedding IS NOT NULL AND v.status='ready'"""


def rank_passages(query: str, candidates: list[dict[str, Any]]) -> None:
    """Keep other organizations' near-identical notices from crowding out a comparison."""
    candidates.sort(key=lambda row: -row["rerank_score"])
    if re.search(
        r"\b(agree|disagree|compare|both|conflict|contradict|inconsistent)\b", query, re.IGNORECASE
    ):
        relevant = {id(row) for row in focus(query, candidates)}
        candidates.sort(key=lambda row: id(row) not in relevant)


def retrieve(
    db: Session,
    owner: UUID,
    question: str,
    documents: list[UUID] | None = None,
    pipeline: int | None = None,
    previous: str | None = None,
    threshold: float | None = None,
) -> Retrieval:
    start = perf_counter()
    validate_scope(db, owner, documents)
    pipeline = pipeline or settings.pipeline_version
    query = rewrite(question, previous if pipeline >= 4 else None)
    if not query.strip() or models.count(query) > 470:
        raise ValueError("Enter a question of 1 to 470 tokens")
    vector = models.embed([query])[0]
    embedded = perf_counter()
    params = {
        "owner": owner,
        "ids": documents,
        "vector": json.dumps(vector),
        "limit": settings.semantic_limit,
    }
    semantic = db.execute(
        text(
            COLUMNS
            + SCOPED
            + " ORDER BY c.embedding <=> CAST(:vector AS vector),v.filename,c.ordinal,c.id LIMIT :limit"
        ),
        params,
    ).mappings()
    merged: dict[UUID, dict[str, Any]] = {}
    for i, row in enumerate(semantic, 1):
        merged[row["chunk_id"]] = {**row, "semantic_rank": i, "rrf": 1 / (60 + i)}
    if pipeline >= 2:
        words = list(dict.fromkeys(re.findall(r"\w+", query.lower())))[:80]
        ts = "websearch_to_tsquery('english',:terms)"
        lexical = db.execute(
            text(
                COLUMNS
                + f",ts_rank_cd(c.search_vector,{ts}) AS lexical_score"
                + SCOPED
                + f" AND c.search_vector @@ {ts} ORDER BY lexical_score DESC,similarity DESC,v.filename,c.ordinal,c.id LIMIT :limit"
            ),
            {**params, "terms": " OR ".join(words), "limit": settings.lexical_limit},
        ).mappings()
        for i, row in enumerate(lexical, 1):
            entry = merged.setdefault(row["chunk_id"], {**row, "rrf": 0.0})
            entry["lexical_rank"] = i
            entry["rrf"] += 1 / (60 + i)
    candidates = sorted(merged.values(), key=lambda r: -r["rrf"])
    before_rank = perf_counter()
    if pipeline >= 3 and candidates:
        candidates = candidates[: settings.rerank_limit]
        scores = models.rerank(query, [r["content"] for r in candidates])
        for entry, score in zip(candidates, scores, strict=True):
            entry["rerank_score"] = score
        rank_passages(query, candidates)
    minimum = settings.relevance_threshold if threshold is None else threshold
    matches = []
    for position, entry in enumerate(candidates, 1):
        entry["rank"] = position
        if entry["similarity"] >= minimum:
            matches.append(entry)
    timing = {
        "embedding_ms": (embedded - start) * 1000,
        "lookup_ms": (before_rank - embedded) * 1000,
        "rerank_ms": (perf_counter() - before_rank) * 1000,
        "retrieval_ms": (perf_counter() - start) * 1000,
    }
    return Retrieval(query, candidates, matches[: settings.evidence_limit], timing, pipeline)
