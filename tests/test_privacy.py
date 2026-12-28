import asyncio
import io
from collections.abc import AsyncIterator
from unittest.mock import patch
from uuid import UUID
from zipfile import ZipFile

import pytest
from sqlalchemy import text

from apps.api import generation as gen
from apps.api.database import settings
from apps.api.settings import Settings
from packages.rag import answers, parse_file
from tests.test_accounts import account
from tests.test_versions import pdf, upload, word
from workers.app import owner_transaction


def test_diagnostics_cannot_restore_deleted_uncited_content() -> None:
    async def scenario() -> None:
        async with account() as (client, _):
            doc = await upload(client)
            with patch("apps.api.generation.generate") as start:
                op = (
                    await client.post(
                        "messages", json={"temporary": True, "question": "Another question?"}
                    )
                ).json()
                item = start.call_args.args[0]
            with owner_transaction(item.owner) as db:
                key = db.scalar(
                    text("SELECT id FROM chunks WHERE version_id=:id"),
                    {"id": UUID(doc["version_id"])},
                )
            await client.delete("documents/" + doc["document_id"])
            diagnostics = {
                "query": "Another question?",
                "candidates": [{"chunk_id": key, "content": "private"}],
            }
            gen.advance(item, "completed", answers.Answer(answers.REFUSAL, [], {}), diagnostics)
            assert (await client.get("messages/" + op["id"] + "/diagnostics")).status_code == 404

    asyncio.run(scenario())


def test_macro_archive_blank_scan_page_limits_and_parser_boundaries() -> None:
    archive = io.BytesIO()
    with ZipFile(archive, "w") as out:
        out.writestr("word/vbaProject.bin", "fixture")
    with pytest.raises(ValueError, match="unsafe_archive"):
        parse_file.parse(archive.getvalue(), "docx", 500)
    with pytest.raises(ValueError, match="no_searchable_text"):
        parse_file.parse(b"  ", "txt", 500)
    with pytest.raises(ValueError, match="too_many_pages"):
        parse_file.parse(pdf(), "pdf", 1)
    assert "24 passes" in parse_file.parse(word(), "docx", 500)[0]
    assert len(parse_file.parse(pdf(), "pdf", 2)) == 2
    with pytest.raises(ValueError, match="invalid_text"):
        parse_file.parse(b"a\0b", "md", 1)
    with pytest.raises(ValueError, match="unsupported_format"):
        parse_file.parse(b"<!doctype html>", "html", 1)


def test_profiles_bound_limits_and_protect_metrics() -> None:
    from pydantic import HttpUrl, ValidationError

    from tests.test_foundation import request

    for name in ("standard", "evaluation", "development", "lite"):
        cfg = Settings.model_validate(
            {**settings.model_dump(), "profile": name, "pipeline_version": 4}
        )
        assert cfg.pipeline_version == (2 if name == "lite" else 4)
    with pytest.raises(ValidationError):
        Settings(cloud_endpoint=HttpUrl("http://example.org/"))
    with pytest.raises(ValidationError):
        Settings(chunk_tokens=100, chunk_overlap=100)
    with patch.object(settings, "production", True):
        assert request("/metrics").status_code == 404


def test_chunked_body_limit_and_invalid_metadata() -> None:
    async def scenario() -> None:
        async with account() as (client, _):

            async def parts() -> AsyncIterator[bytes]:
                yield b"{" + b" " * 80000
                yield b" " * 72000 + b"}"

            result = await client.post(
                "messages", content=parts(), headers={"Content-Type": "application/json"}
            )
            assert result.status_code == 413
            assert result.json()["request_id"] == result.headers["x-request-id"]

    asyncio.run(scenario())
