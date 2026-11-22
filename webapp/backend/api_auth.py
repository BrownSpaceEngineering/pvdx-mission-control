from __future__ import annotations

import datetime as dt
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

import auth
from db import audit, transaction, utcnow
from deps import current_user, get_db

router = APIRouter(prefix="/auth", tags=["auth"])

FAILED_LOGIN_LIMIT = 10
FAILED_LOGIN_WINDOW = dt.timedelta(minutes=15)


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


@router.post("/login")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    conn: sqlite3.Connection = Depends(get_db),
) -> dict:
    settings = request.app.state.settings
    now = utcnow()
    username = auth.normalize_username(body.username)
    if auth.recent_failed_logins(conn, username, now - FAILED_LOGIN_WINDOW) >= FAILED_LOGIN_LIMIT:
        raise HTTPException(status_code=429, detail="Too many failed logins. Try again in 15 minutes.")
    user = auth.authenticate(conn, username, body.password)
    with transaction(conn):
        if user is None:
            audit(conn, now, "public", "auth.login_failed", username=username)
        else:
            token = auth.create_session(conn, user["id"], now, settings.session_hours)
            audit(conn, now, user["username"], "auth.login")
    if user is None:
        raise HTTPException(status_code=401, detail="Wrong username or password")
    response.set_cookie(
        auth.SESSION_COOKIE,
        token,
        max_age=int(settings.session_hours * 3600),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"username": user["username"], "role": user["role"]}


@router.post("/logout")
def logout(request: Request, response: Response, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    token = request.cookies.get(auth.SESSION_COOKIE)
    if token:
        auth.end_session(conn, token)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict | None = Depends(current_user)) -> dict:
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return {"username": user["username"], "role": user["role"]}
