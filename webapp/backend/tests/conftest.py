from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient

import auth
import bus as bus_module
import db
from app import create_app
from settings import Settings

TEAM_USER = "ops"
TEAM_PASSWORD = "correct horse battery"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=str(tmp_path / "test.db"),
        redis_url="redis://unused",
        background_tasks=False,
        fake_telemetry=False,
        submissions_per_hour=3,
    )


@pytest.fixture
def redis_client() -> fakeredis.FakeRedis:
    return fakeredis.FakeRedis()


@pytest.fixture
def app(settings: Settings, redis_client: fakeredis.FakeRedis):
    return create_app(settings, bus_client=redis_client)


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


@pytest.fixture
def team_client(app, settings: Settings) -> TestClient:
    with db.connection(settings.db_path) as conn:
        auth.create_user(conn, TEAM_USER, TEAM_PASSWORD, db.utcnow())
    c = TestClient(app)
    response = c.post("/auth/login", json={"username": TEAM_USER, "password": TEAM_PASSWORD})
    assert response.status_code == 200, response.text
    return c


@pytest.fixture
def dispatcher(app):
    return app.state.dispatcher


def image_bytes(seed: int = 0) -> bytes:
    return bytes((i * 7 + seed) % 256 for i in range(8192))


def heartbeat(redis_client, at: dt.datetime | None = None) -> None:
    at = at or db.utcnow()
    redis_client.set(bus_module.HEARTBEAT_KEY, json.dumps({"version": 1, "at": at.isoformat(), "station": "test"}))


def status_entry(job_id: str, attempt: int, state: str, **extra) -> dict:
    body = {"version": 1, "job_id": job_id, "attempt": attempt, "state": state, **extra}
    return {b"type": b"job.status", b"json": json.dumps(body).encode()}


def picture_entry(downlink_id: str, payload: bytes, **overrides) -> dict:
    body = {
        "version": 1,
        "downlink_id": downlink_id,
        "kind": "picture",
        "format": "gray4",
        "width": 256,
        "height": 64,
        "size": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "received_at": db.utcnow().isoformat(),
        **overrides,
    }
    return {b"type": b"downlink.picture", b"json": json.dumps(body).encode(), b"payload": payload}
