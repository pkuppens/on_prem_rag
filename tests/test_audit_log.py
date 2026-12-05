"""The request log of the query service."""

import logging

from fastapi.testclient import TestClient

from backend.query_service.api.app import app

TOKEN = "eyJhbGciOiJIUzI1NiJ9.payload-of-a-secret.signature"


def logged_caller(caplog, headers: dict) -> str:
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="audit"):
        TestClient(app, client=("audit-log", 50000)).get("/api/v1/health", headers=headers)
    (line,) = [r.getMessage() for r in caplog.records if r.name == "audit"]
    return line.rsplit("token=", 1)[1]


def test_no_part_of_the_token_is_logged(caplog):
    """As a security officer I want no credentials in logs, so a leaked log cannot be used to sign in."""
    caller = logged_caller(caplog, {"Authorization": f"Bearer {TOKEN}"})

    assert not any(TOKEN[i : i + 6] in caplog.text for i in range(len(TOKEN) - 5))
    assert caller == logged_caller(caplog, {"Authorization": f"Bearer {TOKEN}"})
    assert caller != logged_caller(caplog, {"Authorization": "Bearer another-token"})
    assert logged_caller(caplog, {}) == "anonymous"
