"""End-to-end recovery using a disposable local SMTP sink."""

import os
import subprocess
from collections.abc import Iterator
from secrets import token_urlsafe
from uuid import uuid4

import httpx
import pytest

from scripts.test_native import executable, free_port


@pytest.fixture
def mailpit(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    if "TEST_PG_PORT" not in os.environ:
        from testcontainers.core.container import DockerContainer

        with DockerContainer("axllent/mailpit:v1.27.4").with_exposed_ports(1025, 8025) as box:
            host = box.get_container_host_ip()
            monkeypatch.setattr("apps.api.accounts.settings.smtp_host", host)
            monkeypatch.setattr(
                "apps.api.accounts.settings.smtp_port", int(box.get_exposed_port(1025))
            )
            yield f"http://{host}:{box.get_exposed_port(8025)}"
        return
    try:
        binary = executable("mailpit")
    except SystemExit:
        pytest.skip("Install Mailpit for the native SMTP test")
    smtp, web = free_port(), free_port()
    monkeypatch.setattr("apps.api.accounts.settings.smtp_host", "127.0.0.1")
    monkeypatch.setattr("apps.api.accounts.settings.smtp_port", int(smtp))
    with subprocess.Popen(
        [
            binary,
            "--disable-version-check",
            "--smtp",
            f"127.0.0.1:{smtp}",
            "--listen",
            f"127.0.0.1:{web}",
        ],
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        env={k: v for k, v in os.environ.items() if not k.startswith("MP_")},
    ) as process:
        try:
            yield f"http://127.0.0.1:{web}"
        finally:
            process.terminate()


def test_local_smtp_reset(mailpit: str) -> None:
    import asyncio

    from apps.api.main import app

    async def scenario() -> None:
        async with httpx.AsyncClient(base_url=mailpit, trust_env=False) as inbox:
            for _ in range(60):
                try:
                    if (await inbox.get("/readyz")).is_success:
                        break
                except httpx.TransportError:
                    pass
                await asyncio.sleep(0.1)
            else:
                pytest.fail("SMTP sink did not become ready")
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
            ) as client:
                email = f"{uuid4()}@example.org"
                credentials = {"email": email, "password": token_urlsafe(24)}
                (await client.post("auth/register", json=credentials)).raise_for_status()
                (
                    await client.post("auth/forgot-password", json={"email": email})
                ).raise_for_status()
                messages = (
                    (await inbox.get("/api/v1/messages")).raise_for_status().json()["messages"]
                )
                assert len(messages) == 1 and messages[0]["To"][0]["Address"] == email
                mail = (
                    (await inbox.get("/api/v1/message/" + messages[0]["ID"]))
                    .raise_for_status()
                    .json()
                )
                code = mail["Text"].strip().splitlines()[-1]
                credentials["password"] = token_urlsafe(24)
                (
                    await client.post(
                        "auth/reset-password",
                        json={"token": code, "password": credentials["password"]},
                    )
                ).raise_for_status()
                (await client.post("auth/login", json=credentials)).raise_for_status()

    asyncio.run(scenario())
