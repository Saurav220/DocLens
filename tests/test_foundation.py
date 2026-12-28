import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.api import main
from apps.api.settings import Settings
from scripts.bootstrap import bootstrap
from workers.app import app as worker


def request(path: str) -> httpx.Response:
    async def send() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://test"
        ) as client:
            return await client.request("GET", path)

    return asyncio.run(send())


def test_live_without_dependencies() -> None:
    assert request("/health/live").json() == {"status": "ok"}
    assert worker.main == "doclens"


def test_ready() -> None:
    with (
        patch.object(main, "postgres_connection", return_value=True),
        patch.object(main, "redis", return_value=True),
    ):
        response = request("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "postgres": "ok", "redis": "ok"}


def test_db_down() -> None:
    with (
        patch.object(main, "postgres_connection", side_effect=OSError("secret")),
        patch.object(main, "redis", return_value=True),
    ):
        response = request("/health/ready")
    assert response.status_code == 503
    assert response.json()["postgres"] == "unavailable"
    assert "secret" not in response.text


def test_cache_down() -> None:
    with (
        patch.object(main, "postgres_connection", return_value=True),
        patch.object(main, "redis", side_effect=RedisConnectionError("offline")),
    ):
        response = request("/health/ready")
    assert response.status_code == 503
    assert response.json()["redis"] == "unavailable"


def test_model_probe() -> None:
    with patch.object(httpx.AsyncClient, "get", new_callable=AsyncMock) as get:
        get.return_value = httpx.Response(
            200, json={"version": "test"}, request=httpx.Request("GET", "http://test")
        )
        assert request("/health/ollama").json() == {"ollama": "ok"}
        get.side_effect = httpx.ConnectError("offline")
        assert request("/health/ollama").json() == {"ollama": "unavailable"}
    assert asyncio.run(main.probe(AsyncMock(return_value=False))) == "unavailable"


def test_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "")
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("POSTGRES_PASSWORD", "hidden")
    monkeypatch.setenv("POSTGRES_PORT", "70000")
    with pytest.raises(ValidationError):
        Settings()


def test_setup_preserves_existing_configuration(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("POSTGRES_PASSWORD=\n")
    bootstrap(tmp_path)
    original = (tmp_path / ".env").read_text()
    assert len(original.split("=")[1].strip()) == 48
    bootstrap(tmp_path)
    assert (tmp_path / ".env").read_text() == original
