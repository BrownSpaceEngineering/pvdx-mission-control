from __future__ import annotations

import re

import pytest

import auth
import db
from tests.conftest import TEAM_PASSWORD, TEAM_USER


def _team_paths(app) -> list[tuple[str, str]]:
    found = []
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith(("/team", "/cache", "/dev")):
            continue
        concrete = re.sub(r"\{[^}]+\}", "x", path)
        for method in operations:
            found.append((method.upper(), concrete))
    return found


def test_every_team_route_needs_a_login(client, app):
    routes = _team_paths(app)
    assert len(routes) >= 20
    for method, path in routes:
        response = client.request(method, path, json={})
        assert response.status_code == 401, f"{method} {path} answered {response.status_code}"


def test_login_me_logout(team_client):
    assert team_client.get("/auth/me").json() == {"username": TEAM_USER, "role": "team"}
    assert team_client.get("/team/overview").status_code == 200
    assert team_client.post("/auth/logout").status_code == 200
    assert team_client.get("/auth/me").status_code == 401
    assert team_client.get("/team/overview").status_code == 401


def test_session_cookie_is_http_only(client, settings):
    with db.connection(settings.db_path) as conn:
        auth.create_user(conn, TEAM_USER, TEAM_PASSWORD, db.utcnow())
    response = client.post("/auth/login", json={"username": TEAM_USER, "password": TEAM_PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_wrong_password_and_unknown_user_look_the_same(client, settings):
    with db.connection(settings.db_path) as conn:
        auth.create_user(conn, TEAM_USER, TEAM_PASSWORD, db.utcnow())
    wrong = client.post("/auth/login", json={"username": TEAM_USER, "password": "nope nope nope"})
    unknown = client.post("/auth/login", json={"username": "nobody", "password": "nope nope nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_repeated_failures_lock_out_the_username(client, settings):
    with db.connection(settings.db_path) as conn:
        auth.create_user(conn, TEAM_USER, TEAM_PASSWORD, db.utcnow())
    for _ in range(10):
        client.post("/auth/login", json={"username": TEAM_USER, "password": "wrong password!"})
    locked = client.post("/auth/login", json={"username": TEAM_USER, "password": TEAM_PASSWORD})
    assert locked.status_code == 429


def test_disabled_user_loses_access(team_client, settings):
    with db.connection(settings.db_path) as conn:
        auth.set_disabled(conn, TEAM_USER, True)
    assert team_client.get("/team/overview").status_code == 401
    response = team_client.post("/auth/login", json={"username": TEAM_USER, "password": TEAM_PASSWORD})
    assert response.status_code == 401


def test_password_change_ends_sessions(team_client, settings):
    with db.connection(settings.db_path) as conn:
        auth.set_password(conn, TEAM_USER, "another long password")
    assert team_client.get("/auth/me").status_code == 401


@pytest.mark.parametrize(
    ("username", "password"),
    [("x", "long enough password"), ("Has Space", "long enough password"), ("ops2", "short")],
)
def test_weak_credentials_are_refused(settings, username, password):
    with db.connection(settings.db_path) as conn, pytest.raises(ValueError):
        auth.create_user(conn, username, password, db.utcnow())


def test_password_hashes_verify():
    stored = auth.hash_password("correct horse battery")
    assert auth.verify_password("correct horse battery", stored)
    assert not auth.verify_password("wrong", stored)
    assert not auth.verify_password("anything", "garbage")
