from __future__ import annotations

import datetime as dt
import sqlite3

from db import audit, iso, transaction
from jobs import Conflict


def current(conn: sqlite3.Connection, now: dt.datetime) -> sqlite3.Row | None:
    row = conn.execute(
        "SELECT * FROM passes WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is not None and row["ends_at"] <= iso(now):
        conn.execute(
            "UPDATE passes SET ended_at = ends_at, ended_by = 'system' WHERE id = ? AND ended_at IS NULL",
            (row["id"],),
        )
        audit(conn, now, "system", "pass.ended", pass_id=row["id"], reason="time limit")
        return None
    return row


def start(
    conn: sqlite3.Connection, actor: str, now: dt.datetime, minutes: float, byte_budget: int
) -> sqlite3.Row:
    with transaction(conn):
        if current(conn, now) is not None:
            raise Conflict("A pass is already active")
        cursor = conn.execute(
            "INSERT INTO passes (started_at, started_by, ends_at, byte_budget) VALUES (?, ?, ?, ?)",
            (iso(now), actor, iso(now + dt.timedelta(minutes=minutes)), byte_budget),
        )
        pass_id = cursor.lastrowid
        audit(conn, now, actor, "pass.started", pass_id=pass_id, minutes=minutes, byte_budget=byte_budget)
    return conn.execute("SELECT * FROM passes WHERE id = ?", (pass_id,)).fetchone()


def end(conn: sqlite3.Connection, actor: str, now: dt.datetime) -> None:
    with transaction(conn):
        row = current(conn, now)
        if row is None:
            raise Conflict("No pass is active")
        conn.execute(
            "UPDATE passes SET ended_at = ?, ended_by = ? WHERE id = ?", (iso(now), actor, row["id"])
        )
        audit(conn, now, actor, "pass.ended", pass_id=row["id"], reason="ended by team")


def add_bytes(conn: sqlite3.Connection, pass_id: int, count: int) -> None:
    conn.execute(
        "UPDATE passes SET bytes_sent = MAX(0, bytes_sent + ?) WHERE id = ?", (count, pass_id)
    )


def to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "started_at": row["started_at"],
        "started_by": row["started_by"],
        "ends_at": row["ends_at"],
        "byte_budget": row["byte_budget"],
        "bytes_sent": row["bytes_sent"],
    }
