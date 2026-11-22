from __future__ import annotations

import datetime as dt
import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('team')),
    disabled      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id     INTEGER PRIMARY KEY,
    at     TEXT NOT NULL,
    actor  TEXT NOT NULL,
    action TEXT NOT NULL,
    job_id TEXT,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS ix_audit_action ON audit_log (action, at);

CREATE TABLE IF NOT EXISTS jobs (
    id             TEXT PRIMARY KEY,
    kind           TEXT NOT NULL CHECK (kind IN ('image', 'command')),
    command        TEXT,
    args           TEXT,
    payload        BLOB,
    size           INTEGER NOT NULL DEFAULT 0,
    sha256         TEXT,
    priority       INTEGER NOT NULL,
    state          TEXT NOT NULL,
    submitted_by   TEXT NOT NULL,
    client_key     TEXT,
    reviewed_by    TEXT,
    review_note    TEXT,
    attempt        INTEGER NOT NULL DEFAULT 0,
    bytes_done     INTEGER NOT NULL DEFAULT 0,
    error          TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    expires_at     TEXT,
    dispatched_at  TEXT,
    deadline_at    TEXT,
    last_status_at TEXT,
    pass_id        INTEGER
);
CREATE INDEX IF NOT EXISTS ix_jobs_queue ON jobs (state, priority, created_at);
CREATE INDEX IF NOT EXISTS ix_jobs_client ON jobs (client_key, created_at);

CREATE TABLE IF NOT EXISTS passes (
    id          INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL,
    started_by  TEXT NOT NULL,
    ends_at     TEXT NOT NULL,
    ended_at    TEXT,
    ended_by    TEXT,
    byte_budget INTEGER NOT NULL DEFAULT 0,
    bytes_sent  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS downlinks (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    format      TEXT,
    width       INTEGER,
    height      INTEGER,
    size        INTEGER NOT NULL,
    sha256      TEXT NOT NULL,
    data        BLOB NOT NULL,
    received_at TEXT NOT NULL,
    stored_at   TEXT NOT NULL,
    info        TEXT
);
"""

_ISO_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"

def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)

def iso(moment: dt.datetime) -> str:
    return moment.astimezone(dt.UTC).strftime(_ISO_FORMAT)

def parse_iso(text: str) -> dt.datetime:
    moment = dt.datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.UTC)
    return moment

def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn

def init(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
    finally:
        conn.close()

@contextmanager
def connection(path: str) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
    finally:
        conn.close()

@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")

def meta_secret(conn: sqlite3.Connection, key: str) -> str:
    conn.execute(
        "INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (key, secrets.token_hex(32))
    )
    return conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()[0]

def audit(
    conn: sqlite3.Connection,
    now: dt.datetime,
    actor: str,
    action: str,
    job_id: str | None = None,
    **detail: object,
) -> None:
    conn.execute(
        "INSERT INTO audit_log (at, actor, action, job_id, detail) VALUES (?, ?, ?, ?, ?)",
        (
            iso(now),
            actor,
            action,
            job_id,
            json.dumps(detail, sort_keys=True, default=str) if detail else None,
        ),
    )

def audit_entries(conn: sqlite3.Connection, limit: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id, at, actor, action, job_id, detail FROM audit_log ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "at": r["at"],
            "actor": r["actor"],
            "action": r["action"],
            "job_id": r["job_id"],
            "detail": json.loads(r["detail"]) if r["detail"] else {},
        }
        for r in rows
    ]
