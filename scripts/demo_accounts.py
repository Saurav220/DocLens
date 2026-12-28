"""Exercise two disposable identities against a local API. Never print credentials."""

import asyncio
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx


@asynccontextmanager
async def temporary_user(client: httpx.AsyncClient) -> AsyncIterator[httpx.AsyncClient]:
    body = {"email": f"demo-{uuid4()}@example.org", "password": secrets.token_urlsafe(32)}
    (await client.post("auth/register", json=body)).raise_for_status()
    login = (await client.post("auth/login", json=body)).raise_for_status()
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    try:
        yield client
    finally:
        (
            await client.request(
                "DELETE", "users/me", json={"password": body["password"], "confirm": True}
            )
        ).raise_for_status()


async def demonstrate(a: httpx.AsyncClient, b: httpx.AsyncClient) -> None:
    async with temporary_user(a), temporary_user(b):
        mine = (await a.get("users/me")).raise_for_status().json()
        other = (await b.get("users/me")).raise_for_status().json()
        if mine["id"] == other["id"]:
            raise RuntimeError("Session mix-up")
        token = (
            (await a.post("api-tokens", json={"label": "demo", "scopes": ["documents:read"]}))
            .raise_for_status()
            .json()
        )
        if (await b.delete("api-tokens/" + token["id"])).status_code != 404:
            raise RuntimeError("Unexpected cross-account response")
        headers = {"Authorization": "Bearer " + token["token"]}
        (await a.get("documents", headers=headers)).raise_for_status()
        (await a.delete("api-tokens/" + token["id"])).raise_for_status()
        if (await a.get("documents", headers=headers)).status_code != 401:
            raise RuntimeError("Token still active")
    print("Verified separate accounts and token revocation. Removed both demo accounts.")


async def main() -> None:
    base = "http://127.0.0.1:8000/api/v1/"
    async with (
        httpx.AsyncClient(base_url=base, trust_env=False) as a,
        httpx.AsyncClient(base_url=base, trust_env=False) as b,
    ):
        await demonstrate(a, b)


if __name__ == "__main__":
    asyncio.run(main())
