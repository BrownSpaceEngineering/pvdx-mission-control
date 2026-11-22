from __future__ import annotations

import hashlib
import hmac
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

import display
import jobs
from db import connection, utcnow
from deps import get_db

router = APIRouter(tags=["public"])


def _client_key(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    secret = request.app.state.client_key_secret.encode()
    return hmac.new(secret, host.encode(), hashlib.sha256).hexdigest()


async def _read_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail=f"Images are at most {limit} bytes")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(status_code=413, detail=f"Images are at most {limit} bytes")
    return bytes(body)


@router.get("/display")
def display_format() -> dict:
    return {**display.DESCRIPTION, "levels": display.LEVELS, "bytes": display.BYTES}


@router.post("/public/submissions", status_code=201)
async def submit_image(request: Request) -> dict:
    payload = await _read_body(request, display.BYTES)
    settings = request.app.state.settings
    client_key = _client_key(request)

    def save() -> dict:
        with connection(settings.db_path) as conn:
            return jobs.public_view(jobs.submit_image(conn, payload, client_key, utcnow(), settings))

    return await run_in_threadpool(save)


@router.get("/public/submissions/{job_id}")
def submission_status(job_id: str, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    row = conn.execute(
        "SELECT * FROM jobs WHERE id = ? AND kind = 'image' AND submitted_by = 'public'", (job_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No such submission")
    return jobs.public_view(row)
