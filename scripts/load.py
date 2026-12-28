"""Locust scenario for a local instance. Every virtual reader owns a different document."""

import secrets
import time
from urllib.parse import urlparse
from uuid import uuid4

from locust import HttpUser, between, task


class Reader(HttpUser):
    host = "http://127.0.0.1:8000"
    wait_time = between(0.25, 0.75)

    def on_start(self) -> None:
        if urlparse(self.host).hostname not in ("localhost", "127.0.0.1", "::1"):
            raise RuntimeError("Use an isolated local development instance")
        self.password = secrets.token_urlsafe(32)
        user = {"email": f"load-{uuid4().hex}@example.org", "password": self.password}
        self.client.post("/api/v1/auth/register", json=user).raise_for_status()
        login = self.client.post("/api/v1/auth/login", json=user)
        login.raise_for_status()
        self.client.headers.update({"X-CSRF-Token": login.json()["csrf_token"]})
        self.marker = uuid4().hex
        upload = self.client.post(
            "/api/v1/documents",
            files={
                "files": (
                    "guide.txt",
                    f"The reading room opens at eight every morning. Visitor reference {self.marker}.".encode(),
                )
            },
        )
        upload.raise_for_status()
        info = upload.json()["items"][0]
        self.document = info["document_id"]
        for _ in range(120):
            state = self.client.get(
                "/api/v1/ingestion-jobs/" + info["job_id"], name="job status"
            ).json()["stage"]
            if state == "ready":
                return
            if state == "failed":
                break
            time.sleep(0.25)
        raise RuntimeError("Ingestion did not become ready")

    @task(2)
    def library(self) -> None:
        with self.client.get("/api/v1/documents", catch_response=True) as response:
            if response.ok and [d["id"] for d in response.json()["items"]] != [self.document]:
                response.failure("Unexpected library scope")

    @task(3)
    def search(self) -> None:
        with self.client.post(
            "/api/v1/search",
            json={"query": "When does the reading room open?"},
            catch_response=True,
        ) as response:
            if response.ok:
                rows = response.json()["items"]
                if not rows or any(
                    r["document_id"] != self.document or self.marker not in r["content"]
                    for r in rows
                ):
                    response.failure("Unexpected evidence")

    @task
    def session(self) -> None:
        self.client.get("/api/v1/users/me")

    def on_stop(self) -> None:
        if self.client.headers.get("X-CSRF-Token"):
            self.client.delete(
                "/api/v1/users/me", json={"confirm": True, "password": self.password}
            )
