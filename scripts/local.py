"""Run a persistent, loopback-only DocLens workstation with native tools on PATH."""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

from apps.api.settings import Settings
from scripts.bootstrap import bootstrap
from scripts.models import install
from scripts.test_native import executable

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "data/native"
STOP = STATE / "stop"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HOST = "127.0.0.1"


def listening(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.12)
        return sock.connect_ex((HOST, port)) == 0


def start_db(cfg: Settings, stack: ExitStack, *, database_only: bool = False) -> None:
    folder = STATE / "postgres"
    ctl = [executable("pg_ctl"), "-D", str(folder)]
    password = cfg.postgres_password.get_secret_value()
    if not (folder / "PG_VERSION").exists():
        if database_only:
            raise SystemExit("No existing native database cluster. No services started.")
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete_on_close=False, dir=STATE) as pw:
            pw.write(password + "\n")
            pw.close()
            subprocess.run(
                [
                    executable("initdb"),
                    "-D",
                    str(folder),
                    "-U",
                    cfg.postgres_user,
                    "--encoding=UTF8",
                    "--locale=C",
                    "--auth=scram-sha-256",
                    "--pwfile",
                    pw.name,
                ],
                check=True,
                creationflags=FLAGS,
                stdout=subprocess.DEVNULL,
            )
    subprocess.run(
        [
            *ctl,
            "-l",
            str(STATE / "postgres.log"),
            "-o",
            f"-h {HOST} -p {cfg.postgres_port} -c log_min_error_statement=panic -c log_statement=none -c log_parameter_max_length_on_error=0",
            "start",
        ],
        creationflags=FLAGS,
        check=True,
    )
    stack.callback(subprocess.run, [*ctl, "stop", "-m", "fast"], creationflags=FLAGS, check=True)
    if database_only:
        return
    with psycopg.connect(
        host=HOST,
        port=cfg.postgres_port,
        user=cfg.postgres_user,
        password=password,
        dbname="postgres",
        autocommit=True,
    ) as pg:
        if not pg.execute(
            "SELECT 1 FROM pg_database WHERE datname=%s", (cfg.postgres_db,)
        ).fetchone():
            pg.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(cfg.postgres_db)))
    command.upgrade(Config("alembic.ini"), "head")


def halt(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stop", action="store_true", help="Ask the running local supervisor to stop."
    )
    parser.add_argument("--no-web", action="store_true", help="Run pnpm dev separately.")
    parser.add_argument(
        "--db-only",
        action="store_true",
        help="Start only the existing native cluster for offline recovery.",
    )
    parser.add_argument(
        "--cpu", action="store_true", help="Disable GPU discovery for a new Ollama process."
    )
    parser.add_argument(
        "--pull", action="store_true", help="Download the configured Ollama model if missing."
    )
    opts = parser.parse_args()
    os.chdir(ROOT)
    STATE.mkdir(parents=True, exist_ok=True)
    if opts.stop:
        STOP.touch()
        return
    if opts.db_only and opts.pull:
        parser.error("Model downloads are unavailable during database recovery.")
    if opts.db_only and not (ROOT / ".env").is_file():
        raise SystemExit("Restore the matching native .env before recovery.")
    bootstrap(ROOT)
    cfg = Settings()
    if (
        cfg.production
        or cfg.postgres_host != HOST
        or cfg.redis_url.host != HOST
        or cfg.smtp_host != HOST
    ):
        raise SystemExit("Use the default loopback-only development settings.")
    redis_port = cfg.redis_url.port or 6379
    ports = [cfg.postgres_port, redis_port, cfg.smtp_port, 8025, 8000]
    if not opts.no_web and not opts.db_only:
        ports.append(3000)
    for port in ports:
        if listening(port):
            raise SystemExit(f"Port {port} is busy. No services started.")
    STOP.unlink(missing_ok=True)
    if opts.db_only:
        with ExitStack() as recovery:
            start_db(cfg, recovery, database_only=True)
            print("Recovery mode. Only the existing PostgreSQL cluster is running.", flush=True)
            try:
                while not STOP.exists():
                    if not listening(cfg.postgres_port):
                        raise RuntimeError("PostgreSQL stopped during recovery")
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
            finally:
                STOP.unlink(missing_ok=True)
        return
    install(cfg.model_dir)
    python = sys.executable
    processes: dict[str, subprocess.Popen[bytes]] = {}
    with ExitStack() as stack:

        def launch(
            name: str, cmd: list[str], port: int = 0, cwd: Path = ROOT, /, **extra: str
        ) -> None:
            output = stack.enter_context((STATE / (name + ".log")).open("ab"))
            child = subprocess.Popen(
                cmd,
                cwd=cwd,
                creationflags=FLAGS,
                env={**os.environ, **extra},
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=output,
            )
            processes[name] = child
            stack.callback(halt, child)
            if not port:
                return
            for _ in range(120):
                if child.poll() is not None:
                    break
                if listening(port):
                    return
                time.sleep(0.2)
            raise RuntimeError(f"Could not start {name}. See data/native/{name}.log")

        start_db(cfg, stack)
        launch(
            "redis",
            [
                executable("redis-server"),
                "--bind",
                HOST,
                "--port",
                str(redis_port),
                "--save",
                "",
                "--appendonly",
                "no",
            ],
            redis_port,
            STATE,
        )
        launch(
            "mailpit",
            [
                executable("mailpit"),
                "--listen",
                HOST + ":8025",
                "--smtp",
                f"{HOST}:{cfg.smtp_port}",
            ],
            8025,
            STATE,
        )
        local = cfg.ollama_url.host == HOST and cfg.ollama_url.port == 11434
        if local and not listening(11434):
            try:
                ollama = executable("ollama")
            except SystemExit:
                print("Ollama missing. Retrieval remains available.")
            else:
                devices = (
                    {
                        "CUDA_VISIBLE_DEVICES": "-1",
                        "OLLAMA_VULKAN": "0",
                        "GGML_VK_VISIBLE_DEVICES": "-1",
                    }
                    if opts.cpu
                    else {}
                )
                launch(
                    "ollama",
                    [ollama, "serve"],
                    11434,
                    OLLAMA_HOST=HOST + ":11434",
                    OLLAMA_MODELS=str(ROOT / "data/ollama"),
                    OLLAMA_NO_CLOUD="1",
                    OLLAMA_NUM_PARALLEL="1",
                    OLLAMA_FLASH_ATTENTION="false",
                    # Disable llama.cpp's multi-prompt host cache on small machines.
                    LLAMA_ARG_CACHE_RAM="0",
                    **devices,
                    OLLAMA_KEEP_ALIVE=os.getenv("OLLAMA_KEEP_ALIVE", "2m"),
                    OLLAMA_MAX_LOADED_MODELS="1",
                )
        if opts.pull:
            if not local:
                raise SystemExit("Only local Ollama pulls are supported.")
            with httpx.Client(
                base_url=str(cfg.ollama_url), timeout=1800, trust_env=False
            ) as client:
                tags = client.get("/api/tags").raise_for_status().json()["models"]
                if cfg.ollama_model not in [m["name"] for m in tags]:
                    print("Pulling", cfg.ollama_model, flush=True)
                    client.post(
                        "/api/pull", json={"model": cfg.ollama_model, "stream": False}
                    ).raise_for_status()
        launch(
            "worker",
            [
                python,
                "-m",
                "celery",
                "-A",
                "workers.app:app",
                "worker",
                "--pool=solo",
                "--concurrency=1",
                "--loglevel=WARNING",
                "--without-gossip",
                "--without-mingle",
            ],
        )
        launch(
            "api",
            [
                python,
                "-m",
                "uvicorn",
                "apps.api.main:app",
                "--host",
                HOST,
                "--port",
                "8000",
                "--no-access-log",
            ],
            8000,
        )
        launch("maintenance", [python, "-m", "scripts.maintenance", "--watch"])
        if not opts.no_web:
            build = ROOT / "apps/web/.next"
            server = build / "standalone/apps/web"
            if not (server / "server.js").is_file():
                raise SystemExit("Run pnpm build first or pass --no-web.")
            shutil.copytree(build / "static", server / ".next/static", dirs_exist_ok=True)
            launch(
                "web",
                [executable("node"), "server.js"],
                3000,
                server,
                HOSTNAME=HOST,
                PORT="3000",
                API_URL="http://127.0.0.1:8000",
                NEXT_TELEMETRY_DISABLED="1",
            )
        print(
            "DocLens is running at http://127.0.0.1:" + ("8000/docs" if opts.no_web else "3000"),
            flush=True,
        )
        print("Stop with Ctrl+C or uv run python -m scripts.local --stop", flush=True)
        try:
            while not STOP.exists():
                for name, child in processes.items():
                    if child.poll() is not None:
                        raise RuntimeError(f"{name} exited. See data/native/{name}.log")
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            STOP.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
