import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import time
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from sqlalchemy import text

from apps.api.main import app
from scripts.demo_accounts import demonstrate
from workers.app import owner_transaction


def test_account_walkthrough() -> None:
    async def scenario() -> None:
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
            ) as a,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
            ) as b,
        ):
            await demonstrate(a, b)

    asyncio.run(scenario())


def test_private_account() -> None:
    async def scenario() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
        ) as client:
            credentials = {"email": f"{uuid4()}@example.org", "password": "A long test password"}
            assert (await client.get("users/me")).status_code == 401
            assert (await client.post("auth/register", json=credentials)).status_code == 201
            login = await client.post("auth/login", json=credentials)
            assert login.status_code == 200
            me = await client.get("users/me")
            assert me.json()["email"] == credentials["email"]
            assert "password" not in me.text
            assert (await client.patch("users/me", json={"theme": "dark"})).status_code == 403
            client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
            assert (await client.patch("users/me", json={"theme": "dark"})).json()[
                "theme"
            ] == "dark"
            assert (await client.post("auth/logout")).status_code == 204
            assert (await client.get("users/me")).status_code == 401

    asyncio.run(scenario())


@asynccontextmanager
async def account() -> AsyncIterator[tuple[httpx.AsyncClient, dict[str, str]]]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as client:
        info = {"email": f"{uuid4()}@example.org", "password": "A long test password"}
        assert (await client.post("auth/register", json=info)).status_code == 201
        login = await client.post("auth/login", json=info)
        client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        yield client, info


def test_owner_isolation_and_token_permissions() -> None:
    async def scenario() -> None:
        async with account() as (a, _), account() as (b, _):
            owner = UUID((await a.get("users/me")).json()["id"])
            with owner_transaction(owner) as db:
                db.execute(
                    text("INSERT INTO documents(owner_id,title) VALUES (:id,'Owner only')"),
                    {"id": owner},
                )
            assert (await b.get("documents")).json()["items"] == []
            assert (await a.get("documents")).json()["items"][0]["title"] == "Owner only"
            created = await a.post(
                "api-tokens", json={"label": "reader", "scopes": ["documents:read"]}
            )
            assert created.status_code == 201
            token = created.json()
            header = {"Authorization": "Bearer " + token["token"]}
            assert token["token"] not in (await a.get("api-tokens")).text
            assert (await b.get("api-tokens")).json()["items"] == []
            assert (await b.delete("api-tokens/" + token["id"])).status_code == 404
            assert (await b.get("documents", headers=header)).json()["items"][0][
                "title"
            ] == "Owner only"
            assert (await b.get("api-tokens", headers=header)).status_code == 403
            wrong = (
                await a.post("api-tokens", json={"label": "chat", "scopes": ["chat:read"]})
            ).json()
            assert (
                await a.get("documents", headers={"Authorization": "Bearer " + wrong["token"]})
            ).status_code == 403
            assert (await a.delete("api-tokens/" + token["id"])).status_code == 204
            assert (await a.get("documents", headers=header)).status_code == 401
            with owner_transaction(owner) as db:
                db.execute(text("UPDATE api_tokens SET expires_at=now()-interval '1 hour'"))
            assert (
                await a.get("documents", headers={"Authorization": "Bearer " + wrong["token"]})
            ).status_code == 401

    asyncio.run(scenario())


def test_recovery_revokes_all_credentials_and_deletion() -> None:
    async def scenario() -> None:
        async with account() as (a, info), account() as (other, _):
            old = (
                await a.post("api-tokens", json={"label": "old", "scopes": ["documents:read"]})
            ).json()["token"]
            with patch("smtplib.SMTP") as smtp:
                forgot = await a.post("auth/forgot-password", json={"email": info["email"]})
                assert forgot.status_code == 202
                message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
                code = message.get_content().strip().splitlines()[-1]
                assert code not in forgot.text
            body = {"token": code, "password": "My new password here"}
            assert (await a.post("auth/reset-password", json=body)).status_code == 204
            assert (await a.post("auth/reset-password", json=body)).status_code == 400
            assert (await a.get("users/me")).status_code == 401
            assert (
                await a.get("documents", headers={"Authorization": "Bearer " + old})
            ).status_code == 401
            assert (await other.get("users/me")).status_code == 200
            assert (await a.post("auth/login", json=info)).status_code == 401
            info["password"] = body["password"]
            login = await a.post("auth/login", json=info)
            a.headers["X-CSRF-Token"] = login.json()["csrf_token"]
            assert (
                await a.request("DELETE", "users/me", json={"password": "wrong", "confirm": True})
            ).status_code == 403
            assert (
                await a.request(
                    "DELETE", "users/me", json={"password": body["password"], "confirm": True}
                )
            ).status_code == 204
            assert (await a.post("auth/login", json=info)).status_code == 401
            assert (await other.get("users/me")).status_code == 200

    asyncio.run(scenario())


def test_session_limit_revocation_and_expiry() -> None:
    async def scenario() -> None:
        with patch("apps.api.sessions.settings.session_limit", 1):
            async with (
                account() as (a, info),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
                ) as b,
            ):
                login = await b.post("auth/login", json=info)
                assert (await a.get("users/me")).status_code == 401
                assert (await b.get("auth/csrf")).json() == login.json()
                b.headers["X-CSRF-Token"] = login.json()["csrf_token"]
                assert (await b.post("auth/logout-all")).status_code == 204
                assert (await b.get("users/me")).status_code == 401
                assert (await a.post("auth/login", json=info)).status_code == 200
                with patch("apps.api.sessions.now_seconds", return_value=time() + 1801):
                    assert (await a.get("users/me")).status_code == 401
                with patch("apps.api.sessions.now_seconds", return_value=10**10):
                    assert (await a.get("users/me")).status_code == 401

    asyncio.run(scenario())


def test_services_ready() -> None:
    async def scenario() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            assert (await c.get("/health/ready")).status_code == 200

    asyncio.run(scenario())


def test_sensitive_inputs_and_auth_limits() -> None:
    async def scenario() -> None:
        async with account() as (a, info):
            assert (await a.post("auth/register", json=info)).status_code == 409
            with patch("apps.api.accounts.settings.registration_open", False):
                assert (await a.post("auth/register", json=info)).status_code == 403
            response = await a.post("auth/login", json={**info, "password": "short-leak"})
            assert response.status_code == 422 and "short-leak" not in response.text
            assert response.headers["cache-control"] == "no-store"
            with patch("apps.api.accounts.settings.auth_rate_limit", 1):
                assert (await a.post("auth/login", json=info)).status_code == 429

    asyncio.run(scenario())
