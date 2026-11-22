from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import re
import secrets
import sqlite3

from db import iso

SESSION_COOKIE = "pvdx_session"
MIN_PASSWORD_LENGTH = 10
USERNAME_PATTERN = re.compile(r"^[a-z0-9_.-]{2,32}$")
ROLE_TEAM = "team"

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text.encode())


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        expected = _unb64(digest)
        actual = hashlib.scrypt(
            password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
    except (ValueError, TypeError):
        return False
    return scheme == "scrypt" and hmac.compare_digest(actual, expected)


_DUMMY_HASH = hash_password(secrets.token_hex(16))


def normalize_username(username: str) -> str:
    return username.strip().lower()


def check_new_credentials(username: str, password: str) -> None:
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError("Usernames are 2-32 characters: lowercase letters, digits, '.', '_' or '-'")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Passwords need at least {MIN_PASSWORD_LENGTH} characters")


def create_user(conn: sqlite3.Connection, username: str, password: str, now: dt.datetime) -> int:
    username = normalize_username(username)
    check_new_credentials(username, password)
    try:
        cursor = conn.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
            (username, hash_password(password), ROLE_TEAM, iso(now)),
        )
    except sqlite3.IntegrityError:
        raise ValueError(f"User {username!r} already exists") from None
    return int(cursor.lastrowid)


def set_password(conn: sqlite3.Connection, username: str, password: str) -> None:
    username = normalize_username(username)
    check_new_credentials(username, password)
    cursor = conn.execute(
        "UPDATE users SET password_hash = ? WHERE username = ?", (hash_password(password), username)
    )
    if cursor.rowcount != 1:
        raise ValueError(f"No user {username!r}")
    conn.execute(
        "DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE username = ?)", (username,)
    )


def set_disabled(conn: sqlite3.Connection, username: str, disabled: bool) -> None:
    username = normalize_username(username)
    cursor = conn.execute(
        "UPDATE users SET disabled = ? WHERE username = ?", (int(disabled), username)
    )
    if cursor.rowcount != 1:
        raise ValueError(f"No user {username!r}")
    if disabled:
        conn.execute(
            "DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE username = ?)",
            (username,),
        )


def list_users(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT username, role, disabled, created_at FROM users ORDER BY username"
    ).fetchall()


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> sqlite3.Row | None:
    row = conn.execute(
        "SELECT id, username, role, password_hash, disabled FROM users WHERE username = ?",
        (normalize_username(username),),
    ).fetchone()
    if row is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, row["password_hash"]) or row["disabled"]:
        return None
    return row


def recent_failed_logins(conn: sqlite3.Connection, username: str, since: dt.datetime) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE action = 'auth.login_failed' "
        "AND json_extract(detail, '$.username') = ? AND at > ?",
        (normalize_username(username), iso(since)),
    ).fetchone()[0]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int, now: dt.datetime, hours: float) -> str:
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (iso(now),))
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (_token_hash(token), user_id, iso(now), iso(now + dt.timedelta(hours=hours))),
    )
    return token


def session_user(conn: sqlite3.Connection, token: str, now: dt.datetime) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT u.id, u.username, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ? AND u.disabled = 0",
        (_token_hash(token), iso(now)),
    ).fetchone()


def end_session(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
