"""Describe the shared HTTP behaviours implemented outside individual route signatures."""

from typing import Any

from fastapi import FastAPI

from apps.api.sessions import COOKIE

PUBLIC = {"auth/register", "auth/login", "auth/forgot-password", "auth/reset-password"}
FAILURES = {
    400: "Invalid request",
    401: "Account credentials required",
    403: "Insufficient scope or missing CSRF token",
    404: "Resource unavailable",
    409: "Conflicting operation",
    410: "Source removed",
    413: "Request too large",
    422: "Invalid fields",
    429: "Request limit reached",
    503: "Service unavailable",
}


def scopes(path: str, verb: str) -> list[str]:
    if path.startswith(("auth/", "users/", "api-tokens")) or path == "messages/cloud-preview":
        return []
    if path.startswith(("documents", "ingestion-jobs")):
        return ["documents:" + {"get": "read", "delete": "delete"}.get(verb, "write")]
    if path == "search":
        return ["search:read"]
    if path.startswith("evaluations"):
        return ["evaluations:" + ("read" if verb == "get" else "write")]
    result = ["chat:read" if verb == "get" else "chat:write"]
    if path.endswith("/diagnostics") or "/citations/" in path:
        result.append("documents:read")
    return result


class Service(FastAPI):
    def openapi(self) -> dict[str, Any]:
        if self.openapi_schema:
            return self.openapi_schema
        schema = super().openapi()
        components = schema["components"]
        components["securitySchemes"] = {
            "BrowserSession": {
                "type": "apiKey",
                "in": "cookie",
                "name": COOKIE,
                "description": "Issued by POST /auth/login.",
            },
            "CSRF": {
                "type": "apiKey",
                "in": "header",
                "name": "X-CSRF-Token",
                "description": "Use the token from login or GET /auth/csrf.",
            },
            "PersonalToken": {
                "type": "http",
                "scheme": "bearer",
                "description": "Personal API token with the listed scopes.",
            },
        }
        components["schemas"]["Problem"] = {
            "type": "object",
            "required": ["error", "request_id"],
            "properties": {
                "error": {
                    "type": "object",
                    "required": ["code", "message"],
                    "properties": {"code": {"type": "string"}, "message": {"type": "string"}},
                },
                "request_id": {"type": "string", "format": "uuid"},
            },
        }
        for route, verbs in schema["paths"].items():
            if not route.startswith("/api/v1/"):
                continue
            path = route.removeprefix("/api/v1/")
            for verb, operation in verbs.items():
                operation["tags"] = [path.split("/")[0]]
                if path not in PUBLIC:
                    auth: dict[str, list[str]] = {"BrowserSession": []}
                    if verb != "get":
                        auth["CSRF"] = []
                    operation["security"] = [auth]
                    if allowed := scopes(path, verb):
                        operation["security"].append({"PersonalToken": []})
                        operation["description"] = (
                            operation.get("description", "")
                            + "\n\nPersonal tokens need "
                            + " and ".join(allowed)
                            + "."
                        ).strip()
                if verb == "post" and (
                    path in ("documents", "messages") or path.endswith(("/versions", "/regenerate"))
                ):
                    operation.setdefault("parameters", []).append(
                        {
                            "in": "header",
                            "name": "Idempotency-Key",
                            "description": "Reuse the key only for the same operation and payload.",
                            "schema": {"type": "string", "maxLength": 128},
                        }
                    )
                responses = operation["responses"]
                for response in responses.values():
                    response.setdefault("headers", {})["X-Request-ID"] = {
                        "schema": {"type": "string", "format": "uuid"}
                    }
                if path.endswith("/events"):
                    responses["200"]["content"] = {
                        "text/event-stream": {"schema": {"type": "string"}}
                    }
                    operation["description"] += (
                        " Resume with Last-Event-ID. Only validated answers emit text."
                    )
                if path.endswith("/content"):
                    responses["200"]["content"] = {
                        "application/json": {"schema": {"type": "object"}},
                        "application/octet-stream": {
                            "schema": {"type": "string", "format": "binary"}
                        },
                    }
                for status, label in FAILURES.items():
                    if status == 410 and "/citations/" not in path:
                        continue
                    if status in (400, 409, 413) and verb == "get":
                        continue
                    responses[str(status)] = {
                        "description": label,
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Problem"}}
                        },
                    }
        return schema
