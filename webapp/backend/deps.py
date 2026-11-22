from __future__ import annotations

import sqlite3
from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request

import auth
from db import connection, utcnow
from settings import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    with connection(request.app.state.settings.db_path) as conn:
        yield conn


def current_user(request: Request, conn: sqlite3.Connection = Depends(get_db)) -> dict | None:
    token = request.cookies.get(auth.SESSION_COOKIE)
    if not token:
        return None
    row = auth.session_user(conn, token, utcnow())
    if row is None:
        return None
    return {"id": row["id"], "username": row["username"], "role": row["role"]}


def require_team(user: dict | None = Depends(current_user)) -> dict:
    if user is None or user["role"] != auth.ROLE_TEAM:
        raise HTTPException(status_code=401, detail="Team login required")
    return user
