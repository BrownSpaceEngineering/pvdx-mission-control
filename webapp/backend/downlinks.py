from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3

import display
from db import audit, iso, parse_iso

MAX_BYTES = 4 * 1024 * 1024
ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
KINDS = {"picture", "iv_curve", "file"}

LIST_COLUMNS = "id, kind, format, width, height, size, sha256, received_at, stored_at, info"


def store(conn: sqlite3.Connection, message: dict, payload: bytes | None, now: dt.datetime) -> str:
    downlink_id = message.get("downlink_id")
    kind = message.get("kind", "picture")
    size = message.get("size")
    digest = message.get("sha256")
    if not isinstance(downlink_id, str) or not ID_PATTERN.fullmatch(downlink_id):
        return "invalid_id"
    if kind not in KINDS:
        return "invalid_kind"
    if payload is None or len(payload) > MAX_BYTES:
        return "invalid_payload"
    if size != len(payload) or digest != hashlib.sha256(payload).hexdigest():
        return "checksum_mismatch"

    fmt = message.get("format")
    width, height = message.get("width"), message.get("height")
    if not isinstance(fmt, str):
        fmt = None
    if not (isinstance(width, int) and isinstance(height, int) and 0 < width <= 10000 and 0 < height <= 10000):
        width = height = None
    received_at = message.get("received_at")
    try:
        received = iso(parse_iso(received_at)) if isinstance(received_at, str) else iso(now)
    except ValueError:
        received = iso(now)
    info = {k: message[k] for k in ("simulated", "note") if k in message}

    cursor = conn.execute(
        "INSERT OR IGNORE INTO downlinks (id, kind, format, width, height, size, sha256, data, "
        "received_at, stored_at, info) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            downlink_id,
            kind,
            fmt,
            width,
            height,
            len(payload),
            digest,
            payload,
            received,
            iso(now),
            json.dumps(info) if info else None,
        ),
    )
    if cursor.rowcount != 1:
        return "duplicate"
    audit(conn, now, "ground_station", "downlink.received", downlink_id=downlink_id, size=len(payload))
    return "stored"


def listing(conn: sqlite3.Connection, limit: int) -> list[sqlite3.Row]:
    return conn.execute(
        f"SELECT {LIST_COLUMNS} FROM downlinks ORDER BY received_at DESC LIMIT ?", (limit,)
    ).fetchall()


def get(conn: sqlite3.Connection, downlink_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM downlinks WHERE id = ?", (downlink_id,)).fetchone()


def previewable(row: sqlite3.Row) -> bool:
    return row["format"] in display.PREVIEWABLE and row["width"] is not None


def to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "format": row["format"],
        "width": row["width"],
        "height": row["height"],
        "size": row["size"],
        "sha256": row["sha256"],
        "received_at": row["received_at"],
        "stored_at": row["stored_at"],
        "info": json.loads(row["info"]) if row["info"] else {},
        "previewable": previewable(row),
    }
