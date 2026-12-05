"""Interface tests for session lifetime and external identity providers of the auth service (#278).

Scenarios of openspec/specs/authentication/spec.md (SR-007). The database is a temporary SQLite file; the identity
providers are faked; the app, routing and session handling are real.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.auth_service import main
from backend.auth_service.database import Base
from backend.auth_service.models import Session as DBSession
from backend.auth_service.models import User

PROVIDERS = [("google", "/oauth/google", "google"), ("microsoft", "/oauth/outlook", "outlook")]


@pytest.fixture
def database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'auth.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)

    def get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[main.get_db] = get_db
    yield session_factory
    main.app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def client(database) -> TestClient:
    return TestClient(main.app)


@contextmanager
def configured(*names: str, userinfo: dict | None = None, error: Exception | None = None):
    """Configure exactly these providers, each faked; a callback returns ``userinfo`` or raises ``error``."""
    fakes = {}
    for name in names:
        fake = MagicMock()
        fake.authorize_redirect = AsyncMock(return_value=RedirectResponse(f"https://{name}.example/authorize"))
        fake.authorize_access_token = AsyncMock(return_value={"userinfo": userinfo}, side_effect=error)
        fakes[name] = fake
    with patch.dict(main.oauth._clients, fakes, clear=True):
        patches = [patch.object(main.oauth, name, fake, create=True) for name, fake in fakes.items()]
        for active in patches:
            active.start()
        try:
            yield fakes
        finally:
            for active in reversed(patches):
                active.stop()


def sign_in(client: TestClient, username: str = "carol") -> str:
    credentials = {"username": username, "password": "secret"}  # pragma: allowlist secret
    client.post("/register", json=credentials)
    return client.post("/login", json=credentials).json()["token"]


def me(client: TestClient, token: str):
    return client.get("/me", headers={"Authorization": f"Bearer {token}"})


def age_session(database, token: str, idle: timedelta) -> None:
    with database() as db:
        session = db.get(DBSession, token)
        session.last_active = datetime.now(timezone.utc).replace(tzinfo=None) - idle
        db.commit()


class TestSessionLifetime:
    @pytest.mark.requirement("authentication", "Idle session expires")
    def test_idle_session_is_rejected_and_removed(self, client, database):
        token = sign_in(client)
        age_session(database, token, timedelta(minutes=31))

        assert me(client, token).status_code == 401
        with database() as db:
            assert db.get(DBSession, token) is None

    @pytest.mark.requirement("authentication", "Use keeps a session alive")
    def test_use_restarts_the_idle_period(self, client, database):
        token = sign_in(client)
        age_session(database, token, timedelta(minutes=29))

        assert me(client, token).status_code == 200
        with database() as db:
            idle = datetime.now(timezone.utc).replace(tzinfo=None) - db.get(DBSession, token).last_active
        assert idle < timedelta(minutes=1)

    @pytest.mark.requirement("authentication", "Logout")
    def test_logout_with_an_unknown_token_changes_nothing(self, client):
        token = sign_in(client)

        assert client.post("/logout", headers={"Authorization": "Bearer unknown"}).status_code == 200
        assert me(client, token).status_code == 200


class TestExternalProviders:
    @pytest.mark.requirement("authentication", "Provider not configured")
    @pytest.mark.parametrize("path", ["/oauth/google", "/oauth/google/callback", "/oauth/outlook", "/oauth/outlook/callback"])
    def test_unconfigured_provider(self, client, path):
        with configured():
            assert client.get(path).status_code == 501

    @pytest.mark.requirement("authentication", "Configured providers are listed")
    @pytest.mark.parametrize(
        ("names", "urls"),
        [((), []), (("google",), ["/oauth/google"]), (("google", "microsoft"), ["/oauth/google", "/oauth/outlook"])],
    )
    def test_provider_list(self, client, names, urls):
        with configured(*names):
            providers = client.get("/oauth/providers").json()["providers"]

        assert [provider["name"] for provider in providers] == list(names)
        assert [provider["url"] for provider in providers] == urls

    @pytest.mark.requirement("authentication", "Redirect to the provider")
    @pytest.mark.parametrize(("name", "path", "route"), PROVIDERS)
    def test_redirect_returns_to_the_callback(self, client, name, path, route):
        with configured(name) as fakes:
            response = client.get(path, follow_redirects=False)

        assert response.headers["location"] == f"https://{name}.example/authorize"
        redirect_uri = fakes[name].authorize_redirect.await_args.args[1]
        assert str(redirect_uri).endswith(f"/oauth/{route}/callback")

    @pytest.mark.requirement("authentication", "First external sign-in")
    @pytest.mark.parametrize(("name", "path", "route"), PROVIDERS)
    def test_first_sign_in_creates_a_user_without_password(self, client, database, name, path, route):
        with configured(name, userinfo={"email": "dana@example.com", "name": "Dana"}):
            response = client.get(f"{path}/callback")

        assert response.status_code == 200
        assert me(client, response.json()["token"]).json()["email"] == "dana@example.com"
        with database() as db:
            assert db.query(User).one().password_hash is None

    @pytest.mark.requirement("authentication", "First external sign-in")
    def test_username_falls_back_to_the_email_address(self, client):
        with configured("google", userinfo={"email": "erin@example.com"}):
            response = client.get("/oauth/google/callback")

        assert response.json()["user"]["username"] == "erin"

    @pytest.mark.requirement("authentication", "Returning external user")
    @pytest.mark.parametrize(("name", "path", "route"), PROVIDERS)
    def test_returning_user_is_not_duplicated(self, client, database, name, path, route):
        with configured(name, userinfo={"email": "dana@example.com", "name": "Dana"}):
            first = client.get(f"{path}/callback").json()["token"]
            second = client.get(f"{path}/callback").json()["token"]

        assert first != second
        assert me(client, first).json()["id"] == me(client, second).json()["id"]
        with database() as db:
            assert db.query(User).count() == 1

    @pytest.mark.requirement("authentication", "Account without a password")
    def test_password_sign_in_to_an_external_account(self, client):
        with configured("google", userinfo={"email": "dana@example.com", "name": "Dana"}):
            client.get("/oauth/google/callback")

        response = client.post("/login", json={"username": "Dana", "password": ""})

        assert response.status_code == 401

    @pytest.mark.requirement("authentication", "E-mail address of a password account")
    @pytest.mark.parametrize(("name", "path", "route"), PROVIDERS)
    def test_password_account_is_not_taken_over(self, client, database, name, path, route):
        # Anyone can register any e-mail address, so it must not decide who a provider identity signs in as
        client.post("/register", json={"username": "squatter", "email": "dana@example.com", "password": "secret"})

        with configured(name, userinfo={"email": "dana@example.com", "name": "Dana"}):
            response = client.get(f"{path}/callback")

        assert response.status_code == 409
        assert "token" not in response.json()
        with database() as db:
            assert db.query(DBSession).count() == 0

    @pytest.mark.requirement("authentication", "Display name already taken")
    def test_taken_display_name_gives_a_separate_account(self, client):
        sign_in(client, "Dana")

        with configured("google", userinfo={"email": "dana@example.com", "name": "Dana"}):
            response = client.get("/oauth/google/callback")

        assert response.status_code == 200
        assert response.json()["user"] == {"username": "dana@example.com", "email": "dana@example.com"}

    @pytest.mark.requirement("authentication", "Provider sign-in fails")
    @pytest.mark.parametrize(("name", "path", "route"), PROVIDERS)
    @pytest.mark.parametrize(
        "outcome",
        [{"error": RuntimeError("provider secret detail")}, {"userinfo": None}, {"userinfo": {"name": "No Mail"}}],
        ids=["rejected", "no-userinfo", "no-email"],
    )
    def test_failed_sign_in(self, client, database, name, path, route, outcome):
        with configured(name, **outcome), patch.object(main, "SERVER_DEBUG", False):
            response = client.get(f"{path}/callback")

        assert response.status_code == 401
        assert "secret detail" not in response.text
        with database() as db:
            assert db.query(User).count() == 0
