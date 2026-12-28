"""Exercise a fresh source copy with fresh environments, reusing the host toolchain."""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.test_native import executable

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    os.chdir(ROOT)
    sources = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    ).split(b"\0")
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        not in {
            "VIRTUAL_ENV",
            "UV_PROJECT_ENVIRONMENT",
            "PYTHONPATH",
            "POSTGRES_PASSWORD",
            "APP_DB_PASSWORD",
            "POSTGRES_HOST",
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_PORT",
            "STORAGE_DIR",
            "MODEL_DIR",
            "REDIS_URL",
            "LOG_DIR",
            "CLOUD_ENDPOINT",
            "CLOUD_MODEL",
            "CLOUD_KEY",
            "OLLAMA_URL",
            "API_URL",
            "PRODUCTION",
            "PROFILE",
        }
    }
    env.update(NEXT_TELEMETRY_DISABLED="1", CI="true", UV_LINK_MODE="copy")
    programs = [
        str(Path(executable(cmd)).parent) for cmd in ("initdb", "pg_ctl", "redis-server", "mailpit")
    ]
    env["PATH"] = os.pathsep.join([*programs, env["PATH"]])
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with TemporaryDirectory(prefix="doclens-check-") as folder:
        target = Path(folder)
        for name in sources:
            if not name:
                continue
            rel = Path(os.fsdecode(name))
            if (
                rel.parts[0] in {"data", ".tools", ".venv", ".git"}
                or (rel.name.startswith(".env") and rel.name != ".env.example")
                or (ROOT / rel).is_symlink()
                or not (ROOT / rel).resolve().is_relative_to(ROOT)
            ):
                raise ValueError("Unexpected input file")
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target / rel)
        if (target / ".env").exists() or (target / "node_modules").exists():
            raise ValueError("Expected a clean copy")

        def run(*cmd: str) -> None:
            print("Checking", " ".join(cmd), flush=True)
            subprocess.run(
                [executable(cmd[0]), *cmd[1:]], cwd=target, env=env, check=True, creationflags=flags
            )

        run("uv", "sync", "--locked")
        run("uv", "run", "--frozen", "python", "scripts/bootstrap.py")
        run("uv", "run", "--frozen", "python", "scripts/models.py")
        run("uv", "run", "--frozen", "python", "-m", "scripts.openapi", "--check")
        run("uv", "run", "--frozen", "python", "-m", "scripts.release", "--candidate")
        run("uv", "run", "--frozen", "python", "-m", "scripts.review", "--check")
        run("uv", "run", "--frozen", "python", "scripts/test_native.py", "-q", "--tb=short")
        run("pnpm", "install", "--frozen-lockfile")
        run("pnpm", "test")
        run("pnpm", "build")
    print(
        "Fresh-directory verification passed. This check uses tools installed on the current host."
    )


if __name__ == "__main__":
    main()
