"""Build and validate a source ZIP from a committed revision. Never traverse user data."""

import argparse
import hashlib
import io
import posixpath
import re
import stat
import subprocess
import tomllib
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

BLOCKED = {".git", ".venv", ".next", ".tools", "node_modules", "data", "__pycache__"}
ROOT_FILES = {
    ".dockerignore",
    ".gitattributes",
    ".gitignore",
    ".python-version",
    ".env.example",
    "evaluations/v1/SHA256",
    "docs/demo.html",
}
TYPES = {
    ".py",
    ".css",
    ".csv",
    ".dockerfile",
    ".ini",
    ".json",
    ".lock",
    ".md",
    ".mjs",
    ".png",
    ".sql",
    ".toml",
    ".ts",
    ".tsx",
    ".yaml",
    ".yml",
}
SECRET_KEYS = {"POSTGRES_PASSWORD", "APP_DB_PASSWORD", "METRICS_TOKEN", "CLOUD_KEY"}


def environment_values(payload: bytes) -> set[bytes]:
    result = set()
    for line in payload.splitlines():
        key, _, value = line.partition(b"=")
        if key.strip().decode("utf8", "ignore") in SECRET_KEYS and value.strip():
            result.add(value.strip().strip(b"'\""))
    return result


def verify_member(name: str, payload: bytes, secrets: set[bytes]) -> None:
    path = PurePosixPath(name)
    if (
        path.is_absolute()
        or ".." in path.parts
        or ":" in name
        or "\\" in name
        or any(p.lower() in BLOCKED for p in path.parts)
        or (path.name.startswith(".env") and name != ".env.example")
        or (name not in ROOT_FILES and path.suffix.lower() not in TYPES)
        or (path.suffix.lower() == ".png" and not name.startswith("docs/screenshots/"))
    ):
        raise ValueError(f"Unexpected distribution member {name}")
    if (
        any(value and value in payload for value in secrets)
        or (name == ".env.example" and environment_values(payload))
        or re.search(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----", payload)
    ):
        raise ValueError(f"Possible secret in {name}")


def validate_archive(data: bytes, prefix: str, secrets: set[bytes]) -> int:
    members = set()
    links = []
    with ZipFile(io.BytesIO(data)) as package:
        for item in package.infolist():
            if not item.filename.startswith(prefix) or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError("Invalid path or symbolic link")
            if item.is_dir():
                continue
            name = item.filename.removeprefix(prefix)
            payload = package.read(item)
            verify_member(name, payload, secrets)
            if name in members:
                raise ValueError(f"Duplicate file {name}")
            members.add(name)
            if name.endswith(".md"):
                for link in re.findall(r"\]\(([^)]+)\)", payload.decode("utf8")):
                    url = urlsplit(link)
                    if url.scheme or url.netloc or not url.path:
                        continue
                    target = posixpath.normpath(
                        posixpath.join(posixpath.dirname(name), unquote(url.path))
                    )
                    links.append((name, target))
    for origin, target in links:
        if target not in members and not any(name.startswith(target + "/") for name in members):
            raise ValueError(f"Missing target {target} in {origin}")
    for required in (
        "README.md",
        "CHANGELOG.md",
        "pyproject.toml",
        "compose.yaml",
        ".env.example",
        "docs/openapi.json",
    ):
        if required not in members:
            raise ValueError(f"Missing {required}")
    return len(members)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Verify the archive in memory without writing it"
    )
    opts = parser.parse_args()
    version = tomllib.loads(
        subprocess.check_output(["git", "show", "HEAD:pyproject.toml"]).decode()
    )["project"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit("Use a semantic release version")
    name = "doclens-" + version
    data = subprocess.check_output(
        ["git", "archive", "--format=zip", "--prefix=" + name + "/", "HEAD"]
    )
    env = Path(".env")
    secrets = environment_values(env.read_bytes()) if env.is_file() else set()
    count = validate_archive(data, name + "/", secrets)
    checksum = hashlib.sha256(data).hexdigest()
    print("Verified", count, "files and local documentation links. SHA-256", checksum)
    if not opts.check:
        out = Path("data/distribution")
        out.mkdir(exist_ok=True, parents=True)
        target = out / (name + ".zip")
        if target.exists() and target.read_bytes() != data:
            raise SystemExit(
                "A different ZIP already exists at the destination. Preserve it first."
            )
        target.write_bytes(data)
        target.with_suffix(".zip.sha256").write_text(
            f"{checksum}  {target.name}\n", encoding="ascii", newline="\n"
        )
        print("Wrote", target)


if __name__ == "__main__":
    main()
