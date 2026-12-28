import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config

from apps.api.database import settings
from evaluations.runner import benchmark, benchmark_index, configuration


def main() -> None:
    cli = argparse.ArgumentParser()
    cli.add_argument("--migrate", action="store_true")
    cli.add_argument("--generate", action="store_true")
    cli.add_argument("--split", choices=["development", "heldout"], default="development")
    cli.add_argument("--pipelines", nargs="+", type=int, choices=range(1, 5), default=[1, 2, 3, 4])
    cli.add_argument("--threshold", type=float, default=settings.relevance_threshold)
    cli.add_argument("--output", type=Path, default=Path("evaluations/reports"))
    opts = cli.parse_args()
    if opts.migrate:
        command.upgrade(Config("alembic.ini"), "head")
    opts.output.mkdir(exist_ok=True, parents=True)
    frozen = configuration()
    digest = None
    if opts.generate:
        with httpx.Client(base_url=str(settings.ollama_url), timeout=15, trust_env=False) as client:
            tags = client.get("/api/tags").raise_for_status().json()["models"]
            digest = next((m["digest"] for m in tags if m["name"] == settings.ollama_model), None)
            if not digest:
                raise SystemExit(
                    "Pull the selected local Ollama model before running generation benchmarks."
                )
    with benchmark_index() as (db, owner, meta):
        print("Index", meta, flush=True)
        for pipeline in opts.pipelines:
            report = benchmark(db, owner, pipeline, opts.split, opts.threshold, opts.generate)
            if report["configuration"] != frozen:
                raise SystemExit(
                    "Pipeline changed during benchmarking. Run again with a frozen configuration."
                )
            report.update(
                ollama_digest=digest,
                index=meta,
                created_at=datetime.now(UTC).isoformat(),
                threshold=opts.threshold,
            )
            target = opts.output / f"{opts.split}-v{pipeline}.json"
            pending = target.with_suffix(".tmp")
            pending.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8", newline="\n")
            pending.replace(target)
            print(pipeline, report["metrics"], report["latency"]["retrieval_ms"], flush=True)


if __name__ == "__main__":
    main()
