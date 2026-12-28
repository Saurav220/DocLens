"""Measure real upload, worker, search and SSE delivery against a loopback DocLens server."""

import argparse
import json
import platform
import secrets
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import numpy as np
import psutil

from apps.api.database import settings
from evaluations.runner import configuration

Row = dict[str, Any]
SERVICE = "http://127.0.0.1:8000/api/v1/"
QUESTIONS = [
    "When does the reading room open?",
    "How many books may a visitor borrow?",
    "Where are the lockers?",
    "When does the reading room close?",
    "How long can a visitor keep books?",
]
SAMPLE = """# Visiting the library

## Hours

The reading room opens at 8 am every weekday. The reading room closes at 6 pm.

## Loans

A visitor may borrow up to six books. Visitors can keep books for fourteen days.

## Facilities

The lockers are next to the front desk. Please bring a library card.
"""


def millis(start: float) -> float:
    return round(1000 * (time.perf_counter() - start), 2)


def stats(rows: list[Row]) -> Row:
    return {
        key: {
            "p50": round(float(np.percentile([r[key] for r in rows], 50)), 2),
            "p95": round(float(np.percentile([r[key] for r in rows], 95)), 2),
        }
        for key in rows[0]
        if key.endswith("_ms")
    }


def memory() -> Row:
    ram = psutil.virtual_memory()
    result: Row = {
        "system_used_mib": round((ram.total - ram.available) / 2**20),
        "system_total_mib": round(ram.total / 2**20),
    }
    if gpu := shutil.which("nvidia-smi"):
        try:
            line = subprocess.check_output(
                [gpu, "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=5,
                text=True,
            ).splitlines()[0]
            name, used, total = line.split(", ")
            result.update(gpu=name, system_gpu_used_mib=int(used), system_gpu_total_mib=int(total))
        except (ValueError, IndexError, subprocess.SubprocessError):
            pass
    return result


def upload(client: httpx.Client, index: int) -> Row:
    content = (SAMPLE + f"\nEdition {index}.").encode("utf8")
    start = time.perf_counter()
    status = (
        client.post("documents", files={"files": (f"guide-{index}.md", content)})
        .raise_for_status()
        .json()["items"][0]
    )
    accepted = millis(start)
    path = "ingestion-jobs/" + status["job_id"]
    for _ in range(1200):
        job = client.get(path).raise_for_status().json()
        if job["stage"] in {"ready", "cancelled", "failed"}:
            break
        time.sleep(0.04)
    elapsed = millis(start)
    if job["stage"] != "ready":
        raise RuntimeError("Worker did not publish a version")
    return {
        "document": status["document_id"],
        "bytes": len(content),
        "accepted_ms": accepted,
        "to_ready_ms": elapsed,
    }


def measure(client: httpx.Client, doc: str, question: str) -> Row:
    start = time.perf_counter()
    op = (
        client.post(
            "messages", json={"question": question, "temporary": True, "document_ids": [doc]}
        )
        .raise_for_status()
        .json()
    )
    path = "messages/" + op["id"]
    stream_ready = millis(start)
    first = None
    stages = []
    with client.stream("GET", path + "/events") as events:
        events.raise_for_status()
        event = ""
        for line in events.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "progress":
                    stages.append(data["stage"])
                if event == "text" and first is None:
                    if "validating" not in stages:
                        raise RuntimeError("Answer text was received before validation")
                    first = millis(start)
                if event in {"failed", "cancelled"}:
                    raise RuntimeError("No validated answer")
    total = millis(start)
    message = client.get(path).raise_for_status().json()
    details = client.get(path + "/diagnostics").raise_for_status().json()
    client.delete(path).raise_for_status()
    if first is None or message["status"] != "completed":
        raise RuntimeError("Missing terminal event")
    return {
        "accepted_ms": stream_ready,
        "first_text_ms": first,
        "total_ms": total,
        **{k: round(v, 2) for k, v in details["timings"].items()},
        "references": len(message["citations"]),
        "stages": stages,
        "usage": details["usage"],
    }


def run(runs: int, unload: bool) -> Row:
    if settings.ollama_url.host not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError("Performance checks require a dedicated local model server")
    if unload:
        with httpx.Client(base_url=str(settings.ollama_url), timeout=60, trust_env=False) as local:
            local.post(
                "/api/generate",
                json={"model": settings.ollama_model, "keep_alive": 0, "stream": False},
            ).raise_for_status()
            for _ in range(100):
                running = local.get("/api/ps").raise_for_status().json()["models"]
                if not any(m["name"] == settings.ollama_model for m in running):
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError("The model was still loaded after the unload request")
    before = memory()
    info = {
        "email": "timing-" + uuid4().hex + "@example.org",
        "password": secrets.token_urlsafe(32),
    }
    with httpx.Client(base_url=SERVICE, trust_env=False, timeout=300) as client:
        client.post("auth/register", json=info).raise_for_status()
        login = client.post("auth/login", json=info).raise_for_status().json()
        client.headers["X-CSRF-Token"] = login["csrf_token"]
        try:
            files = [upload(client, i) for i in range(6)]
            samples = [
                measure(client, files[0]["document"], QUESTIONS[i % len(QUESTIONS)])
                for i in range(runs + 1)
            ]
            with httpx.Client(base_url=str(settings.ollama_url), trust_env=False) as local:
                version = local.get("/api/version").raise_for_status().json()["version"]
                loaded = local.get("/api/ps").raise_for_status().json()["models"]
                model = next(m for m in loaded if m["name"] == settings.ollama_model)
            return {
                "timestamp": datetime.now(UTC).isoformat(),
                "platform": platform.system(),
                "logical_cpus": psutil.cpu_count(),
                "profile": settings.profile,
                "ollama_version": version,
                "ollama_digest": model["digest"],
                "model_vram_mib": round(model.get("size_vram", 0) / 2**20),
                "pipeline": settings.pipeline_version,
                "configuration": configuration(),
                "cold_start": unload,
                "before": before,
                "after": memory(),
                "first_upload_ms": files[0]["to_ready_ms"],
                "warm_uploads": stats(files[1:]),
                "upload_count": len(files),
                "documents_per_second": round(
                    1000 * len(files) / sum(r["to_ready_ms"] for r in files), 3
                ),
                "first_answer": samples[0],
                "warm": stats(samples[1:]),
                "warm_samples": samples[1:],
            }
        finally:
            client.request(
                "DELETE", "users/me", json={"confirm": True, "password": info["password"]}
            ).raise_for_status()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cold", action="store_true", help="Unload the local model before the first request."
    )
    parser.add_argument("--runs", type=int, default=15)
    parser.add_argument("--output", type=Path, default=Path("data/performance.json"))
    options = parser.parse_args()
    if options.runs < 1:
        parser.error("Choose at least one warm run.")
    report = run(options.runs, options.cold)
    options.output.parent.mkdir(exist_ok=True, parents=True)
    options.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8", newline="\n")
    print("Cold", report["first_answer"]["total_ms"], "ms. Warm", report["warm"]["total_ms"])
