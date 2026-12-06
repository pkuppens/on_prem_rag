"""Contract tests: only an administrator manages users and roles (openspec/specs/user-administration)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.auth_service.cli import create_admin
from backend.auth_service.database import Base
from backend.auth_service.main import app, get_db, get_password_hash
from backend.auth_service.models import User


@pytest.fixture
def db_factory(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False)

    def override():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    monkeypatch.setattr("backend.auth_service.cli.SessionLocal", factory)
    monkeypatch.setattr("backend.auth_service.cli.init_db", lambda: None)
    yield factory
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def client(db_factory):
    return TestClient(app)


def add_user(db_factory, username: str, roles: str) -> int:
    with db_factory() as db:
        user = User(username=username, password_hash=get_password_hash("pw"), roles=roles)
        db.add(user)
        db.commit()
        return user.id


def sign_in(client, username: str) -> dict:
    token = client.post("/login", json={"username": username, "password": "pw"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin(client, db_factory):
    add_user(db_factory, "ada", "admin")
    return sign_in(client, "ada")


@pytest.mark.requirement("user-administration", "Only administrators")
@pytest.mark.parametrize("roles", ["user", "gp", "patient", "auditor"])
def test_other_roles_get_403(client, db_factory, roles):
    add_user(db_factory, "bob", roles)
    headers = sign_in(client, "bob")
    assert client.get("/admin/users", headers=headers).status_code == 403
    assert client.post("/admin/users", json={"username": "x", "password": "p"}, headers=headers).status_code == 403
    assert client.put("/admin/users/1/roles", json={"roles": "gp"}, headers=headers).status_code == 403
    assert client.delete("/admin/users/1", headers=headers).status_code == 403


@pytest.mark.requirement("user-administration", "Only administrators")
def test_no_token_gets_401(client):
    assert client.get("/admin/users").status_code == 401


@pytest.mark.requirement("user-administration", "Administrator who is also a care provider")
def test_admin_with_several_roles(client, db_factory):
    add_user(db_factory, "dr", "gp,admin")
    assert client.get("/admin/users", headers=sign_in(client, "dr")).status_code == 200


@pytest.mark.requirement("user-administration", "Create a user")
def test_create_user_with_roles(client, admin):
    r = client.post("/admin/users", json={"username": "gina", "password": "pw", "roles": "gp"}, headers=admin)
    assert r.status_code == 201 and r.json()["roles"] == "gp" and "password" not in r.text
    assert client.post("/login", json={"username": "gina", "password": "pw"}).status_code == 200
    again = client.post("/admin/users", json={"username": "gina", "password": "pw"}, headers=admin)
    assert again.status_code == 400


@pytest.mark.requirement("user-administration", "Change roles")
def test_change_roles_takes_effect_at_once(client, db_factory, admin):
    uid = add_user(db_factory, "gina", "user")
    gina = sign_in(client, "gina")
    r = client.put(f"/admin/users/{uid}/roles", json={"roles": "gp, admin"}, headers=admin)
    assert r.status_code == 200 and r.json()["roles"] == "gp,admin"
    assert client.get("/me", headers=gina).json()["roles"] == "gp,admin"
    assert client.get("/admin/users", headers=gina).status_code == 200


@pytest.mark.requirement("user-administration", "Invalid roles")
@pytest.mark.parametrize("roles", ["wizard", "", "gp,wizard", "auditor,gp"])
def test_invalid_roles_are_refused(client, db_factory, admin, roles):
    uid = add_user(db_factory, "gina", "user")
    assert client.put(f"/admin/users/{uid}/roles", json={"roles": roles}, headers=admin).status_code == 422
    new = {"username": "n", "password": "p", "roles": roles}
    assert client.post("/admin/users", json=new, headers=admin).status_code == 422


@pytest.mark.requirement("user-administration", "Delete a user")
def test_delete_user_ends_sessions(client, db_factory, admin):
    uid = add_user(db_factory, "gina", "gp")
    gina = sign_in(client, "gina")
    assert client.delete(f"/admin/users/{uid}", headers=admin).status_code == 204
    assert client.get("/me", headers=gina).status_code == 401
    assert client.delete(f"/admin/users/{uid}", headers=admin).status_code == 404


@pytest.mark.requirement("user-administration", "The last administrator stays")
def test_last_admin_cannot_be_removed(client, db_factory, admin):
    me = client.get("/me", headers=admin).json()["id"]
    assert client.delete(f"/admin/users/{me}", headers=admin).status_code == 409
    assert client.put(f"/admin/users/{me}/roles", json={"roles": "gp"}, headers=admin).status_code == 409
    other = add_user(db_factory, "second", "admin")
    assert client.put(f"/admin/users/{me}/roles", json={"roles": "gp"}, headers=admin).status_code == 200
    assert other


@pytest.mark.requirement("user-administration", "First administrator")
def test_create_admin_command(client, db_factory):
    assert "Created" in create_admin("ada", "secret")
    assert client.post("/login", json={"username": "ada", "password": "secret"}).status_code == 200
    add_user(db_factory, "gina", "user")
    assert "now an administrator" in create_admin("gina", None)
    with db_factory() as db:
        assert db.query(User).filter_by(username="gina").one().roles == "admin"
