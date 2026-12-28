from apps.api.main import app


def test_openapi_explains_auth_streams_and_failures() -> None:
    spec = app.openapi()
    schemes = spec["components"]["securitySchemes"]
    assert set(schemes) == {"BrowserSession", "CSRF", "PersonalToken"}
    message = spec["paths"]["/api/v1/messages"]["post"]
    assert {"BrowserSession": [], "CSRF": []} in message["security"]
    assert {"PersonalToken": []} in message["security"]
    assert any(p["name"] == "Idempotency-Key" for p in message["parameters"])
    assert message["responses"]["422"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/Problem"
    )
    assert (
        "text/event-stream"
        in spec["paths"]["/api/v1/messages/{mid}/events"]["get"]["responses"]["200"]["content"]
    )
    assert spec["paths"]["/api/v1/users/me"]["delete"]["security"] == [
        {"BrowserSession": [], "CSRF": []}
    ]
    assert spec["paths"]["/api/v1/auth/login"]["post"].get("security", []) == []
