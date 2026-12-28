"""Run integration tests against new, loopback-only PostgreSQL and Redis instances."""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory


def executable(name: str) -> str:
    if path := shutil.which(name):
        return path
    # Optional local portable builds on Windows. Never download tools during tests.
    paths = list(Path(".tools").glob(f"**/{name}.exe"))
    if len(paths) != 1:
        raise SystemExit(f"Put {name} on PATH or use pytest with Docker.")
    return str(paths[0].resolve())


def free_port() -> str:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return str(sock.getsockname()[1])


def run(root: Path) -> int:
    init, ctl, redis = map(executable, ("initdb", "pg_ctl", "redis-server"))
    password = secrets.token_hex(24)
    pwfile = root / "admin"
    pwfile.write_text(password + "\n", encoding="ascii")
    data = root / "db"
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    subprocess.run(
        [
            init,
            "-D",
            str(data),
            "-U",
            "postgres",
            "--auth=scram-sha-256",
            "--pwfile",
            str(pwfile),
            "--encoding=UTF8",
            "--locale=C",
            "--no-sync",
        ],
        check=True,
        creationflags=flags,
        stdout=subprocess.DEVNULL,
    )
    pg_port = free_port()
    command = [ctl, "-D", str(data)]
    subprocess.run(
        [*command, "-l", str(root / "pg.log"), "-o", f"-h 127.0.0.1 -p {pg_port}", "start"],
        check=True,
        creationflags=flags,
    )
    try:
        cache_port = free_port()
        with subprocess.Popen(
            [redis, "--bind", "127.0.0.1", "--port", cache_port, "--save", ""],
            cwd=root,
            creationflags=flags,
            stdout=subprocess.DEVNULL,
        ) as cache:
            try:
                for _ in range(60):
                    if cache.poll() is not None:
                        raise RuntimeError("Redis exited during startup")
                    try:
                        with socket.create_connection(("127.0.0.1", int(cache_port)), timeout=0.2):
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Redis did not start")
                if sys.argv[1:2] == ["--benchmark"]:
                    return subprocess.call(
                        [sys.executable, "-m", "evaluations.run", "--migrate", *sys.argv[2:]],
                        env=dict(
                            os.environ,
                            POSTGRES_PASSWORD=password,
                            POSTGRES_USER="postgres",
                            POSTGRES_DB="postgres",
                            POSTGRES_PORT=pg_port,
                            POSTGRES_HOST="127.0.0.1",
                            APP_DB_PASSWORD=secrets.token_hex(24),
                            REDIS_URL=f"redis://127.0.0.1:{cache_port}/0",
                        ),
                    )
                return subprocess.call(
                    [sys.executable, "-m", "pytest", *sys.argv[1:]],
                    env=dict(
                        os.environ,
                        TEST_PG_PORT=pg_port,
                        TEST_REDIS_PORT=cache_port,
                        TEST_ADMIN_PASSWORD=password,
                    ),
                )
            finally:
                cache.terminate()
    finally:
        subprocess.run([*command, "stop", "-m", "fast"], check=True, creationflags=flags)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="doclens-") as folder:
        result = run(Path(folder))
    sys.exit(result)
