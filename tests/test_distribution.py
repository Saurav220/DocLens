import io
from zipfile import ZipFile

import pytest

from scripts.distribution import validate_archive, verify_member


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        "apps/api/.env.local",
        "data/files/owner/doc",
        "private.pem",
        "apps/db.dump",
        ".tools/x.exe",
        "model.onnx",
        "docs/other.html",
        "apps/web/node_modules/pkg/index.js",
        "../outside",
        "C:/absolute",
    ],
)
def test_distribution_rejects_local_or_unsafe_members(name: str) -> None:
    with pytest.raises(ValueError):
        verify_member(name, b"", set())


def test_distribution_rejects_secrets_in_other_files() -> None:
    with pytest.raises(ValueError, match="secret"):
        verify_member("README.md", b"secret sample token in prose", {b"sample token"})
    with pytest.raises(ValueError, match="secret"):
        verify_member(".env.example", b"APP_DB_PASSWORD=secret", set())
    verify_member(".env.example", b"APP_DB_PASSWORD=\nCLOUD_KEY=\n", set())


def test_distribution_checks_document_links_in_the_zip() -> None:
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("doclens-1/README.md", "[Start](docs/start.md#section)")
        archive.writestr("doclens-1/docs/start.md", "# Section\n\n[Source](../missing.py)")
    with pytest.raises(ValueError, match="missing.py"):
        validate_archive(output.getvalue(), "doclens-1/", set())


def test_distribution_includes_offline_demo() -> None:
    verify_member("docs/demo.html", b"<!doctype html>", set())
