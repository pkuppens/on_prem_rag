"""Contract tests: with sign-in required, the roles of a user decide what they may do.

Scenarios of openspec/specs/access-control/spec.md (SR-011, ADR 0001). Real application and middleware; the auth
service is replaced by a stub that returns the user's roles.
"""

from itertools import count
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.query_service.api.app import app
from backend.query_service.api.middleware import authentication

READ = [("get", "/api/v1/documents"), ("get", "/api/v1/documents/x/content"), ("get", "/api/v1/documents/tasks/x")]
ASK = [("post", "/api/v1/qa"), ("post", "/api/v1/qa/voice"), ("post", "/api/v1/chat"), ("post", "/api/v1/chat/stream")]
SEARCH = [("post", "/api/v1/retrieval/chunks"), ("post", "/api/v1/retrieval/conversations")]
WRITE = [
    ("post", "/api/v1/documents"),
    ("post", "/api/v1/documents/ingest-from-url"),
    ("delete", "/api/v1/documents/x"),
    ("delete", "/api/v1/documents/tasks/x"),
]
RECORDS = READ + ASK + SEARCH + WRITE
_clients = count()
_RealClient = httpx.AsyncClient


@pytest.fixture
def call(monkeypatch):
    """Call a route as a signed-in user with the given roles."""
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.delenv("AUTH_DEFAULT_ROLE", raising=False)

    def as_roles(roles: str, method: str, path: str) -> int:
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"username": "u", "roles": roles}))
        client = TestClient(app, client=(f"rbac-{next(_clients)}", 50000))
        with patch.object(authentication.httpx, "AsyncClient", lambda **kwargs: _RealClient(transport=transport)):
            # No body: a permitted request is rejected for its content (4xx other than 403) or succeeds.
            return client.request(method, path, headers={"Authorization": "Bearer t"}).status_code

    return as_roles


@pytest.mark.requirement("access-control", "Role without access to records")
@pytest.mark.parametrize("roles", ["admin", "auditor", "patient", "user", "unknown", ""])
@pytest.mark.parametrize(("method", "path"), RECORDS)
def test_no_access_to_records(call, roles, method, path):
    assert call(roles, method, path) == 403


@pytest.mark.requirement("access-control", "Care provider")
@pytest.mark.parametrize(("method", "path"), RECORDS)
def test_care_provider(call, method, path):
    assert call("gp", method, path) != 403


@pytest.mark.requirement("access-control", "Several roles")
@pytest.mark.parametrize(("method", "path"), RECORDS)
def test_several_roles(call, method, path):
    """A GP who is also an admin keeps the GP's access; roles never take access away."""
    assert call("admin,gp", method, path) != 403
    assert call("gp,admin", method, path) != 403


@pytest.mark.requirement("access-control", "Default role")
def test_default_role_for_new_accounts(call, monkeypatch):
    monkeypatch.setenv("AUTH_DEFAULT_ROLE", "gp")

    assert call("user", *READ[0]) == 200
    assert call("auditor", *READ[0]) == 403


@pytest.mark.requirement("access-control", "Routes without records")
@pytest.mark.parametrize("path", ["/api/v1/parameter-sets", "/api/v1/speech/info", "/api/v1/health"])
def test_routes_without_records(call, path):
    assert call("user", "get", path) == 200


@pytest.mark.requirement("access-control", "Sign-in not required")
def test_not_enforced_without_sign_in(monkeypatch):
    monkeypatch.delenv("AUTH_REQUIRED", raising=False)

    assert TestClient(app, client=(f"rbac-{next(_clients)}", 50000)).get(READ[0][1]).status_code == 200
