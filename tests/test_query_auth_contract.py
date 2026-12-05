"""Contract tests: the query service requires a session of the auth service when configured.

Scenarios of openspec/specs/authentication/spec.md (SR-007, ADR 0001). Both applications are real; the HTTP call
between them goes straight into the auth app.
"""

from itertools import count
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.auth_service import main as auth
from backend.auth_service.database import Base
from backend.query_service.api.app import app
from backend.query_service.api.middleware import authentication

PROTECTED = "/api/v1/documents"
_clients = count()
_RealClient = httpx.AsyncClient


@pytest.fixture
def sign_in(tmp_path):
    """A user in a fresh auth database; returns a function giving a new session token."""
    engine = create_engine(f"sqlite:///{tmp_path / 'auth.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine, autoflush=False)

    def get_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    auth.app.dependency_overrides[auth.get_db] = get_db
    service = TestClient(auth.app)
    credentials = {"username": "reader", "password": "correct horse"}
    assert service.post("/register", json=credentials).status_code == 200

    def new_token() -> str:
        return service.post("/login", json=credentials).json()["token"]

    new_token.service = service
    yield new_token
    auth.app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def query(monkeypatch):
    """The query service requiring sign-in, calling the auth app (or ``transport``) to check sessions."""
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("AUTH_DEFAULT_ROLE", "gp")  # authorisation has its own contract
    transport = {"value": httpx.ASGITransport(app=auth.app)}
    with patch.object(authentication.httpx, "AsyncClient", lambda **kwargs: _RealClient(transport=transport["value"], **kwargs)):
        client = TestClient(app, client=(f"query-auth-{next(_clients)}", 50000))
        client.transport = transport
        yield client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.requirement("authentication", "Signed-in request")
def test_valid_session(query, sign_in):
    assert query.get(PROTECTED, headers=bearer(sign_in())).status_code == 200


@pytest.mark.requirement("authentication", "Request without a valid session")
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic abc"}, bearer(""), bearer("not-a-session")])
@pytest.mark.parametrize(("method", "path"), [("get", PROTECTED), ("post", "/api/v1/qa"), ("post", "/api/v1/chat")])
def test_no_valid_session(query, sign_in, headers, method, path):
    response = query.request(method, path, headers=headers)

    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert response.headers["content-type"] == "application/problem+json"


@pytest.mark.requirement("authentication", "Request without a valid session")
def test_ended_session(query, sign_in):
    token = sign_in()
    sign_in.service.post("/logout", headers=bearer(token))

    assert query.get(PROTECTED, headers=bearer(token)).status_code == 401


@pytest.mark.requirement("authentication", "Open routes")
@pytest.mark.parametrize("path", ["/health", "/api/v1/health", "/api/v1/health/auth"])
def test_health_stays_open(query, path):
    assert query.get(path).status_code == 200


@pytest.mark.requirement("authentication", "Auth service unavailable")
@pytest.mark.parametrize("failure", ["unreachable", "broken"])
def test_auth_service_unavailable(query, failure):
    def answer(request):
        if failure == "unreachable":
            raise httpx.ConnectError("refused")
        return httpx.Response(500)

    query.transport["value"] = httpx.MockTransport(answer)

    assert query.get(PROTECTED, headers=bearer("any")).status_code == 503


@pytest.mark.requirement("authentication", "Sign-in not required")
@pytest.mark.parametrize("setting", [None, "false"])
def test_off_by_default(monkeypatch, setting):
    if setting is None:
        monkeypatch.delenv("AUTH_REQUIRED", raising=False)
    else:
        monkeypatch.setenv("AUTH_REQUIRED", setting)

    assert TestClient(app, client=(f"query-auth-{next(_clients)}", 50000)).get(PROTECTED).status_code == 200
