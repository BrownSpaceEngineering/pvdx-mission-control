from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

import commands_catalog as catalog
import display
import downlinks
import jobs
import passes
from bus import station_status
from db import audit_entries, utcnow
from deps import get_db, require_team

router = APIRouter(prefix="/team", tags=["team"], dependencies=[Depends(require_team)])

PNG_HEADERS = {"Cache-Control": "no-store"}


def _job(conn: sqlite3.Connection, job_id: str, request: Request) -> dict:
    return jobs.to_dict(jobs.get(conn, job_id), utcnow(), request.app.state.settings)


@router.get("/overview")
def overview(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(require_team),
) -> dict:
    settings = request.app.state.settings
    now = utcnow()
    active = passes.current(conn, now)
    flight = jobs.in_flight(conn)
    counts = {row[0]: row[1] for row in conn.execute("SELECT state, COUNT(*) FROM jobs GROUP BY state")}
    return {
        "now": now.isoformat(),
        "user": user["username"],
        "ground_station": station_status(
            request.app.state.bus, now, settings.heartbeat_max_age_seconds
        ),
        "pass": passes.to_dict(active) if active else None,
        "in_flight": jobs.to_dict(flight, now, settings) if flight else None,
        "counts": counts,
        "limits": {
            "pass_max_minutes": settings.pass_max_minutes,
            "pass_byte_budget": settings.pass_byte_budget,
            "dispatch_deadline_seconds": settings.dispatch_deadline_seconds,
        },
    }


class PassStart(BaseModel):
    minutes: float | None = Field(default=None, gt=0, le=120)
    byte_budget: int | None = Field(default=None, ge=0)


@router.post("/pass/start")
def start_pass(
    request: Request,
    body: PassStart | None = None,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(require_team),
) -> dict:
    settings = request.app.state.settings
    body = body or PassStart()
    row = passes.start(
        conn,
        user["username"],
        utcnow(),
        body.minutes or settings.pass_max_minutes,
        settings.pass_byte_budget if body.byte_budget is None else body.byte_budget,
    )
    return passes.to_dict(row)


@router.post("/pass/end")
def end_pass(conn: sqlite3.Connection = Depends(get_db), user: dict = Depends(require_team)) -> dict:
    passes.end(conn, user["username"], utcnow())
    return {"ok": True}


@router.get("/jobs")
def list_jobs(
    request: Request,
    state: str | None = Query(default=None, description="Comma-separated states"),
    kind: str | None = Query(default=None, pattern="^(image|command)$"),
    limit: int = Query(default=100, ge=1, le=500),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict]:
    settings = request.app.state.settings
    states = [s for s in (state or "").split(",") if s] or None
    now = utcnow()
    return [jobs.to_dict(row, now, settings) for row in jobs.listing(conn, states, kind, limit)]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request, conn: sqlite3.Connection = Depends(get_db)) -> dict:
    return _job(conn, job_id, request)


@router.get("/jobs/{job_id}/image.png")
def job_image(job_id: str, conn: sqlite3.Connection = Depends(get_db)) -> Response:
    job = jobs.get(conn, job_id)
    if job["kind"] != "image" or job["payload"] is None:
        raise HTTPException(status_code=404, detail="This job has no image")
    png = display.to_png(bytes(job["payload"]))
    return Response(content=png, media_type="image/png", headers=PNG_HEADERS)


class ReviewNote(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/jobs/{job_id}/approve")
def approve(
    job_id: str,
    request: Request,
    body: ReviewNote | None = None,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(require_team),
) -> dict:
    jobs.review(conn, job_id, True, user["username"], body.note if body else None, utcnow())
    return _job(conn, job_id, request)


@router.post("/jobs/{job_id}/reject")
def reject(
    job_id: str,
    request: Request,
    body: ReviewNote | None = None,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(require_team),
) -> dict:
    jobs.review(conn, job_id, False, user["username"], body.note if body else None, utcnow())
    return _job(conn, job_id, request)


@router.post("/jobs/{job_id}/cancel")
def cancel(
    job_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(require_team),
) -> dict:
    jobs.cancel(conn, job_id, user["username"], utcnow())
    return _job(conn, job_id, request)


@router.post("/jobs/{job_id}/retry")
def retry(
    job_id: str,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(require_team),
) -> dict:
    jobs.retry(conn, job_id, user["username"], utcnow(), request.app.state.settings)
    return _job(conn, job_id, request)


@router.get("/commands/catalog")
def command_catalog(request: Request) -> list[dict]:
    settings = request.app.state.settings
    return [catalog.to_dict(c, settings) for c in catalog.COMMANDS]


class CommandRequest(BaseModel):
    command: str = Field(max_length=64)
    args: dict = Field(default_factory=dict)
    confirm: str | None = Field(default=None, max_length=64)


@router.post("/commands", status_code=201)
def create_command(
    body: CommandRequest,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    user: dict = Depends(require_team),
) -> dict:
    row = jobs.create_command(
        conn, body.command, body.args, body.confirm, user["username"], utcnow(), request.app.state.settings
    )
    return _job(conn, row["id"], request)


@router.get("/downlinks")
def list_downlinks(
    limit: int = Query(default=50, ge=1, le=500), conn: sqlite3.Connection = Depends(get_db)
) -> list[dict]:
    return [downlinks.to_dict(row) for row in downlinks.listing(conn, limit)]


def _downlink(conn: sqlite3.Connection, downlink_id: str) -> sqlite3.Row:
    row = downlinks.get(conn, downlink_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No such downlink")
    return row


@router.get("/downlinks/{downlink_id}/image.png")
def downlink_image(downlink_id: str, conn: sqlite3.Connection = Depends(get_db)) -> Response:
    row = _downlink(conn, downlink_id)
    if not downlinks.previewable(row):
        raise HTTPException(status_code=404, detail=f"No preview for format {row['format']!r}")
    try:
        png = display.to_png(bytes(row["data"]), row["format"], row["width"], row["height"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return Response(content=png, media_type="image/png", headers=PNG_HEADERS)


@router.get("/downlinks/{downlink_id}/raw")
def downlink_raw(downlink_id: str, conn: sqlite3.Connection = Depends(get_db)) -> Response:
    row = _downlink(conn, downlink_id)
    return Response(
        content=bytes(row["data"]),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{row["id"]}.bin"'},
    )


@router.get("/audit")
def audit_log(
    limit: int = Query(default=100, ge=1, le=1000), conn: sqlite3.Connection = Depends(get_db)
) -> list[dict]:
    return audit_entries(conn, limit)
