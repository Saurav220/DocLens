"""Validate frozen local evaluation evidence without network access or a live model."""

import argparse
import csv
import hashlib
import json
import math
import re
import tomllib
from pathlib import Path
from statistics import mean
from typing import Any

from apps.api.database import settings
from evaluations.fixtures import DATA, load
from evaluations.runner import configuration, measure, summarize
from packages.rag.answers import REFUSAL
from packages.rag.search import Retrieval

REPORTS = Path("evaluations/reports")
TARGETS = {
    "recall": 0.85,
    "precision": 0.60,
    "mrr": 0.75,
    "faithfulness": 0.90,
    "citation_accuracy": 0.95,
    "correct_refusal": 0.90,
}
Row = dict[str, Any]


def read(path: Path) -> Row:
    value: Row = json.loads(path.read_text(encoding="utf8"))
    return value


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def misses(metrics: Row) -> list[str]:
    result = []
    for name, minimum in TARGETS.items():
        metric = metrics.get(name, {})
        value = metric.get("value")
        if not metric.get("n") or value is None or not minimum <= value <= 1:
            result.append(name)
    return result


def verify_answer(row: Row, case: Row, corpus: dict[str, str]) -> Row:
    refs = row["references"]
    labels = case["evidence"]
    quotes = []
    for n, ref in enumerate(refs, 1):
        source, a, b = ref["source"], ref["start"], ref["end"]
        require(
            0 <= a < b <= len(corpus[source]) and corpus[source][a:b] == ref["quote"],
            f"Invalid answer span in {case['id']}",
        )
        quotes.append(f"{ref['quote']} [{n}]")
    answer = "\n\n".join(quotes) or REFUSAL
    allowed = {answer}
    if len({ref["source"] for ref in refs}) >= 2:
        for prefix in ("The sources give different figures.", "The sources disagree."):
            allowed.add(prefix + "\n\n" + answer)
    require(row["answer"] in allowed, f"Unverified answer in {case['id']}")
    return {
        "faithfulness": 1 if refs else None,
        "citation_accuracy": mean(ref in labels for ref in refs) if refs else None,
        "answer_completeness": mean(label in refs for label in labels) if labels else None,
        "correct_refusal": int(not refs) if not labels else None,
        "answered": int(bool(refs)) if labels else None,
    }


def validate(report: Row, split: str, pipeline: int) -> None:
    corpus, cases = load()
    cases = [case for case in cases if case["split"] == split]
    require(report["split"] == split and report["pipeline"] == pipeline, "Wrong report identity")
    require(report["configuration"] == configuration(), "Pipeline code or settings changed")
    require(report["threshold"] == settings.relevance_threshold, "Threshold changed")
    require(
        bool(re.fullmatch(r"[0-9a-f]{64}", report.get("ollama_digest") or "")), "No model digest"
    )
    index = report["index"]
    require(index["dataset_sha256"] == (DATA / "SHA256").read_text().strip(), "Dataset changed")
    # The v1 fixtures each fit in a single chunk. Later corpora must record candidate offsets.
    require(index["documents"] == index["chunks"] == len(corpus), "Unexpected index shape")
    rows = report["cases"]
    require(
        [r["id"] for r in rows] == [c["id"] for c in cases],
        "Missing, duplicated or reordered cases",
    )
    require(
        len(rows) == report["count"] == (70 if split == "development" else 30), "Wrong case count"
    )
    for row, case in zip(rows, cases, strict=True):
        items = [
            {"filename": s["name"], "start_offset": 0, "end_offset": len(corpus[s["name"]])}
            for s in row["sources"]
            if s["similarity"] >= report["threshold"]
        ][: settings.evidence_limit]
        recomputed = measure(case, Retrieval(row["query"], [], items, {}, pipeline))
        for key in (
            "category",
            "question",
            "expected_answer",
            "expected_sources",
            "expected_refusal",
            "ranks",
        ):
            require(row[key] == recomputed[key], f"Wrong {key} for {case['id']}")
        require(
            all(ref["source"] in {s["filename"] for s in items} for ref in row["references"]),
            "Answer cites material outside retrieved evidence",
        )
        expected = {**recomputed["scores"], **verify_answer(row, case, corpus)}
        require(row["scores"] == expected, f"Wrong scores for {case['id']}")
        require(
            all(math.isfinite(ms) and ms >= 0 for ms in row["timings"].values()),
            f"Invalid timing for {case['id']}",
        )
    groups = {c["category"] for c in cases}
    require(set(report["categories"]) == groups, "Missing categories")
    for group in [None, *sorted(groups)]:
        subset = [r for r in rows if not group or r["category"] == group]
        actual = report["categories"][group] if group else report
        for key, expected in summarize(subset).items():
            require(actual[key] == expected, f"Incorrect {key} summary for {group or split}")


def check_reports(folder: Path) -> Row:
    digests = set()
    final: Row = {}
    for split in ("development", "heldout"):
        for pipeline in range(1, 5):
            name = f"{split}-v{pipeline}"
            report = read(folder / f"{name}.json")
            validate(report, split, pipeline)
            digests.add(report["ollama_digest"])
            if split == "heldout" and pipeline == 4:
                final = report
            print("Verified", name, report["count"], "cases")
    require(len(digests) == 1, "Different generator weights across reports")
    failures = misses(final["metrics"])
    require(not failures, "Unverified or missed targets: " + ", ".join(failures))
    return final


def fingerprint(report: Row) -> str:
    return hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()


def check_operations(folder: Path, frozen: Row) -> None:
    from scripts.performance import stats

    timing = read(folder / "performance.json")
    require(
        timing["configuration"] == frozen["configuration"]
        and timing["ollama_digest"] == frozen["ollama_digest"]
        and timing["pipeline"] == 4
        and timing["cold_start"] is True,
        "Timing report differs from the evaluated model or pipeline",
    )
    samples = timing["warm_samples"]
    require(len(samples) >= 15 and timing["warm"] == stats(samples), "Invalid warm samples")
    for sample in [timing["first_answer"], *samples]:
        require(
            sample["references"] > 0
            and "validating" in sample["stages"]
            and 0 < sample["first_text_ms"] <= sample["total_ms"],
            "Missing validated text or source",
        )
    # Local regression budgets for the documented sample workload.
    require(timing["first_answer"]["total_ms"] <= 10000, "Cold answer exceeds 10 s")
    require(timing["warm"]["total_ms"]["p95"] <= 2000, "Warm P95 exceeds 2 s")
    require(timing["warm_uploads"]["to_ready_ms"]["p95"] <= 1000, "Warm indexing P95 exceeds 1 s")
    with (folder / "load.csv").open(encoding="utf8", newline="") as source:
        rows = list(csv.DictReader(source))
    counts = {(r["Type"], r["Name"]): int(r["Request Count"]) for r in rows}
    require(
        all(int(r["Failure Count"]) == 0 for r in rows)
        and counts.get(("POST", "/api/v1/search"), 0) > 0
        and counts.get(("POST", "/api/v1/auth/register"), 0) >= 4
        and counts.get(("DELETE", "/api/v1/users/me"))
        == counts.get(("POST", "/api/v1/auth/register"))
        and counts.get(("", "Aggregated")) == sum(n for (method, _), n in counts.items() if method),
        "Failed or incomplete load test",
    )
    print("Verified local performance and account-isolated load results")


def check_review(report: Row, review: Path) -> None:
    require(review.is_file(), "Human review is outstanding. See docs/REVIEW.md")
    record = read(review)
    require(record["report_sha256"] == fingerprint(report), "Review belongs to different results")
    require(
        record["approved"] is True and record["reviewed_ids"] == [r["id"] for r in report["cases"]],
        "Held-out review is incomplete",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=REPORTS)
    parser.add_argument("--review", type=Path, default=Path("data/review.json"))
    parser.add_argument(
        "--candidate", action="store_true", help="Check measurements before human sign-off."
    )
    args = parser.parse_args()
    try:
        version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
        require(version == read(Path("apps/web/package.json"))["version"], "Version mismatch")
        require(
            version == read(Path("docs/openapi.json"))["info"]["version"],
            "OpenAPI version mismatch",
        )
        final = check_reports(args.reports)
        check_operations(args.reports, final)
        if not args.candidate:
            check_review(final, args.review)
        print(
            "Verified",
            version,
            "candidate evidence" if args.candidate else "evidence and human review",
        )
    except (KeyError, TypeError, ValueError, OSError, IndexError) as exc:
        raise SystemExit(f"Release check failed: {exc}") from None


if __name__ == "__main__":
    main()
