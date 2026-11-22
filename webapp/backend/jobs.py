from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import uuid

import commands_catalog as catalog
import display
from db import audit, iso, parse_iso, transaction
from settings import Settings

PENDING_REVIEW = "pending_review"
REJECTED = "rejected"
QUEUED = "queued"
SENDING = "sending"
DELIVERED = "delivered"
TRANSMITTED = "transmitted"
FAILED = "failed"
CANCELLED = "cancelled"
EXPIRED = "expired"

FINAL_STATES = frozenset({REJECTED, DELIVERED, TRANSMITTED, CANCELLED, EXPIRED})
WAITING_STATES = (PENDING_REVIEW, QUEUED, FAILED)

PRIORITY_COMMAND = 0
PRIORITY_IMAGE = 10

IMAGE_OVERHEAD_BYTES = 128
COMMAND_OVERHEAD_BYTES = 24

PUBLIC_STATUS_TEXT = {
    PENDING_REVIEW: "Waiting for the team to review it",
    REJECTED: "Not approved by the team",
    QUEUED: "Approved, waiting for PVDX to pass over the ground station",
    SENDING: "Being sent to PVDX now",
    DELIVERED: "Delivered to PVDX",
    FAILED: "Not sent yet; the team may try again",
    CANCELLED: "Cancelled",
    EXPIRED: "Expired before it could be sent",
}

LIST_COLUMNS = (
    "id, kind, command, args, size, sha256, priority, state, submitted_by, reviewed_by, "
    "review_note, attempt, bytes_done, error, created_at, updated_at, expires_at, "
    "dispatched_at, deadline_at, last_status_at, pass_id"
)


class JobError(Exception):
    status = 400


class NotFound(JobError):
    status = 404


class Conflict(JobError):
    status = 409


class Invalid(JobError):
    status = 422


class RateLimited(JobError):
    status = 429


def get(conn: sqlite3.Connection, job_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise NotFound("No such job")
    return row


def listing(
    conn: sqlite3.Connection,
    states: list[str] | None = None,
    kind: str | None = None,
    limit: int = 100,
) -> list[sqlite3.Row]:
    sql = f"SELECT {LIST_COLUMNS} FROM jobs"
    clauses, params = [], []
    if states:
        clauses.append(f"state IN ({', '.join('?' * len(states))})")
        params.extend(states)
    if kind:
        clauses.append("kind = ?")
        params.append(kind)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def to_dict(row: sqlite3.Row, now: dt.datetime, settings: Settings) -> dict:
    command = catalog.find(row["command"]) if row["command"] else None
    stalled = (
        row["state"] == SENDING
        and row["last_status_at"] is not None
        and (now - parse_iso(row["last_status_at"])).total_seconds() > settings.stall_after_seconds
    )
    return {
        "id": row["id"],
        "kind": row["kind"],
        "command": row["command"],
        "command_label": command.label if command else None,
        "args": json.loads(row["args"]) if row["args"] else None,
        "size": row["size"],
        "sha256": row["sha256"],
        "priority": row["priority"],
        "state": row["state"],
        "submitted_by": row["submitted_by"],
        "reviewed_by": row["reviewed_by"],
        "review_note": row["review_note"],
        "attempt": row["attempt"],
        "bytes_done": row["bytes_done"],
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "expires_at": row["expires_at"],
        "dispatched_at": row["dispatched_at"],
        "deadline_at": row["deadline_at"],
        "last_status_at": row["last_status_at"],
        "stalled": stalled,
    }


def public_view(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "state": row["state"],
        "status_text": PUBLIC_STATUS_TEXT.get(row["state"], row["state"]),
        "final": row["state"] in FINAL_STATES,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _expire_due(conn: sqlite3.Connection, now: dt.datetime) -> int:
    rows = conn.execute(
        f"SELECT id FROM jobs WHERE state IN ({', '.join('?' * len(WAITING_STATES))}) "
        "AND expires_at IS NOT NULL AND expires_at <= ?",
        (*WAITING_STATES, iso(now)),
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE jobs SET state = ?, updated_at = ? WHERE id = ?", (EXPIRED, iso(now), row["id"])
        )
        audit(conn, now, "system", "job.expired", row["id"])
    return len(rows)


def expire_due(conn: sqlite3.Connection, now: dt.datetime) -> int:
    with transaction(conn):
        return _expire_due(conn, now)


def submit_image(
    conn: sqlite3.Connection, payload: bytes, client_key: str, now: dt.datetime, settings: Settings
) -> sqlite3.Row:
    if len(payload) != display.BYTES:
        raise Invalid(
            f"Display images must be exactly {display.BYTES} bytes "
            f"({display.WIDTH}x{display.HEIGHT}, {display.LEVELS} grey levels); got {len(payload)}"
        )
    job_id = uuid.uuid4().hex
    with transaction(conn):
        recent = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE client_key = ? AND created_at > ?",
            (client_key, iso(now - dt.timedelta(hours=1))),
        ).fetchone()[0]
        if recent >= settings.submissions_per_hour:
            raise RateLimited("Too many submissions from this connection. Try again in an hour.")
        conn.execute(
            "INSERT INTO jobs (id, kind, payload, size, sha256, priority, state, submitted_by, "
            "client_key, created_at, updated_at, expires_at) "
            "VALUES (?, 'image', ?, ?, ?, ?, ?, 'public', ?, ?, ?, ?)",
            (
                job_id,
                payload,
                len(payload),
                hashlib.sha256(payload).hexdigest(),
                PRIORITY_IMAGE,
                PENDING_REVIEW,
                client_key,
                iso(now),
                iso(now),
                iso(now + dt.timedelta(hours=settings.image_expiry_hours)),
            ),
        )
        audit(conn, now, "public", "image.submitted", job_id)
    return get(conn, job_id)


def review(
    conn: sqlite3.Connection,
    job_id: str,
    approve: bool,
    actor: str,
    note: str | None,
    now: dt.datetime,
) -> sqlite3.Row:
    with transaction(conn):
        _expire_due(conn, now)
        job = get(conn, job_id)
        if job["state"] != PENDING_REVIEW:
            raise Conflict(f"This job is {job['state']}, not waiting for review")
        new_state = QUEUED if approve else REJECTED
        conn.execute(
            "UPDATE jobs SET state = ?, reviewed_by = ?, review_note = ?, updated_at = ? WHERE id = ?",
            (new_state, actor, note, iso(now), job_id),
        )
        audit(conn, now, actor, "image.approved" if approve else "image.rejected", job_id, note=note)
    return get(conn, job_id)


def create_command(
    conn: sqlite3.Connection,
    name: str,
    args: object,
    confirm: str | None,
    actor: str,
    now: dt.datetime,
    settings: Settings,
) -> sqlite3.Row:
    command = catalog.find(name)
    if command is None:
        raise Invalid(f"Unknown command {name!r}")
    if not catalog.is_available(command, settings):
        raise Invalid(f"{command.label} is disabled: {command.unavailable_reason}")
    try:
        clean = catalog.validate(command, args, now)
    except ValueError as exc:
        raise Invalid(str(exc)) from None
    if command.risky and (confirm or "").strip() != command.name:
        raise Invalid(f"{command.label} needs confirmation: type {command.name} to confirm")

    expires = now + dt.timedelta(minutes=settings.command_expiry_minutes)
    limit = catalog.latest_send_time(command, clean)
    if limit is not None and limit < expires:
        expires = limit
    job_id = uuid.uuid4().hex
    with transaction(conn):
        conn.execute(
            "INSERT INTO jobs (id, kind, command, args, size, priority, state, submitted_by, "
            "reviewed_by, created_at, updated_at, expires_at) "
            "VALUES (?, 'command', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                job_id,
                command.name,
                json.dumps(clean, sort_keys=True),
                command.data_bytes,
                PRIORITY_COMMAND,
                QUEUED,
                actor,
                actor,
                iso(now),
                iso(now),
                iso(expires),
            ),
        )
        audit(conn, now, actor, "command.created", job_id, command=command.name, args=clean)
    return get(conn, job_id)


def cancel(conn: sqlite3.Connection, job_id: str, actor: str, now: dt.datetime) -> sqlite3.Row:
    with transaction(conn):
        _expire_due(conn, now)
        job = get(conn, job_id)
        if job["state"] not in WAITING_STATES:
            raise Conflict(f"A {job['state']} job can't be cancelled")
        conn.execute(
            "UPDATE jobs SET state = ?, updated_at = ? WHERE id = ?", (CANCELLED, iso(now), job_id)
        )
        audit(conn, now, actor, "job.cancelled", job_id)
    return get(conn, job_id)


def retry(
    conn: sqlite3.Connection, job_id: str, actor: str, now: dt.datetime, settings: Settings
) -> sqlite3.Row:
    with transaction(conn):
        _expire_due(conn, now)
        job = get(conn, job_id)
        if job["state"] != FAILED:
            raise Conflict(f"Only failed jobs can be retried; this one is {job['state']}")
        if job["kind"] == "command":
            problem = catalog.send_problem(job["command"], json.loads(job["args"]), now, settings)
            if problem:
                raise Conflict(problem)
        conn.execute(
            "UPDATE jobs SET state = ?, error = NULL, bytes_done = 0, updated_at = ? WHERE id = ?",
            (QUEUED, iso(now), job_id),
        )
        audit(conn, now, actor, "job.retried", job_id)
    return get(conn, job_id)


def fail(conn: sqlite3.Connection, job_id: str, error: str, actor: str, now: dt.datetime) -> None:
    conn.execute(
        "UPDATE jobs SET state = ?, error = ?, updated_at = ? WHERE id = ?",
        (FAILED, error[:500], iso(now), job_id),
    )
    audit(conn, now, actor, "job.failed", job_id, error=error[:500])


def in_flight(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        f"SELECT {LIST_COLUMNS} FROM jobs WHERE state = ? LIMIT 1", (SENDING,)
    ).fetchone()


def next_queued(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM jobs WHERE state = ? ORDER BY priority, created_at, id LIMIT 1", (QUEUED,)
    ).fetchone()


def send_problem(job: sqlite3.Row, now: dt.datetime, settings: Settings) -> str | None:
    if job["kind"] == "command":
        return catalog.send_problem(job["command"], json.loads(job["args"]), now, settings)
    payload = job["payload"]
    if payload is None or len(payload) != display.BYTES:
        return "The stored image has the wrong size"
    return None


def cost_bytes(job: sqlite3.Row) -> int:
    overhead = IMAGE_OVERHEAD_BYTES if job["kind"] == "image" else COMMAND_OVERHEAD_BYTES
    return job["size"] + overhead


def mark_dispatched(
    conn: sqlite3.Connection,
    job_id: str,
    now: dt.datetime,
    deadline: dt.datetime,
    pass_id: int,
) -> int | None:
    cursor = conn.execute(
        "UPDATE jobs SET state = ?, attempt = attempt + 1, dispatched_at = ?, deadline_at = ?, "
        "bytes_done = 0, error = NULL, last_status_at = NULL, pass_id = ?, updated_at = ? "
        "WHERE id = ? AND state = ?",
        (SENDING, iso(now), iso(deadline), pass_id, iso(now), job_id, QUEUED),
    )
    if cursor.rowcount != 1:
        return None
    return conn.execute("SELECT attempt FROM jobs WHERE id = ?", (job_id,)).fetchone()[0]


def revert_dispatch(
    conn: sqlite3.Connection, job_id: str, attempt: int, error: str, now: dt.datetime
) -> None:
    conn.execute(
        "UPDATE jobs SET state = ?, error = ?, updated_at = ? WHERE id = ? AND attempt = ? AND state = ?",
        (QUEUED, error[:500], iso(now), job_id, attempt, SENDING),
    )
    audit(conn, now, "system", "job.dispatch_failed", job_id, error=error[:500])


def check_deadlines(
    conn: sqlite3.Connection,
    now: dt.datetime,
    grace_seconds: float = 5,
    stall_fail_seconds: float = 300,
) -> int:
    unpicked_cutoff = iso(now - dt.timedelta(seconds=grace_seconds))
    quiet_cutoff = iso(now - dt.timedelta(seconds=stall_fail_seconds))
    with transaction(conn):
        unpicked = conn.execute(
            "SELECT id FROM jobs WHERE state = ? AND last_status_at IS NULL AND deadline_at <= ?",
            (SENDING, unpicked_cutoff),
        ).fetchall()
        for row in unpicked:
            fail(
                conn,
                row["id"],
                "The ground station didn't pick this up before its deadline, so it wasn't sent.",
                "system",
                now,
            )
        quiet = conn.execute(
            "SELECT id FROM jobs WHERE state = ? AND last_status_at IS NOT NULL AND last_status_at <= ?",
            (SENDING, quiet_cutoff),
        ).fetchall()
        for row in quiet:
            minutes = round(stall_fail_seconds / 60)
            fail(
                conn,
                row["id"],
                f"No update from the ground station for {minutes} minutes. "
                "PVDX may or may not have received it.",
                "system",
                now,
            )
    return len(unpicked) + len(quiet)


STATION_STATES = {"accepted", "sending", "delivered", "transmitted", "failed"}


def apply_status(conn: sqlite3.Connection, message: dict, now: dt.datetime) -> str:
    job_id = message.get("job_id")
    attempt = message.get("attempt")
    state = message.get("state")
    if (
        not isinstance(job_id, str)
        or isinstance(attempt, bool)
        or not isinstance(attempt, int)
        or state not in STATION_STATES
    ):
        return "invalid"
    with transaction(conn):
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return "unknown_job"
        if attempt != row["attempt"]:
            return "stale_attempt"
        if row["state"] not in (SENDING, FAILED):
            return "ignored"
        if state == "transmitted" and row["kind"] != "command":
            return "invalid_for_kind"

        stamp = iso(now)
        if state in ("accepted", "sending"):
            done = message.get("bytes_done", row["bytes_done"])
            if isinstance(done, bool) or not isinstance(done, int):
                done = row["bytes_done"]
            done = max(0, min(done, row["size"]))
            conn.execute(
                "UPDATE jobs SET state = ?, error = NULL, bytes_done = ?, last_status_at = ?, "
                "updated_at = ? WHERE id = ?",
                (SENDING, done, stamp, stamp, job_id),
            )
        elif state in ("delivered", "transmitted"):
            final = DELIVERED if state == "delivered" else TRANSMITTED
            conn.execute(
                "UPDATE jobs SET state = ?, error = NULL, bytes_done = size, last_status_at = ?, "
                "updated_at = ? WHERE id = ?",
                (final, stamp, stamp, job_id),
            )
            audit(conn, now, "ground_station", f"job.{final}", job_id, attempt=attempt)
        else:
            error = str(message.get("error") or "The ground station reported a failure")[:500]
            conn.execute(
                "UPDATE jobs SET state = ?, error = ?, last_status_at = ?, updated_at = ? WHERE id = ?",
                (FAILED, error, stamp, stamp, job_id),
            )
            audit(conn, now, "ground_station", "job.failed", job_id, attempt=attempt, error=error)
    return "applied"
