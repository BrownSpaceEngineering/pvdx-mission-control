from __future__ import annotations

import datetime as dt
import json
import sqlite3

import redis

import display
from db import parse_iso

CONTRACT_VERSION = 1
JOBS_STREAM = "gs:jobs"
STATUS_STREAM = "gs:status"
DOWNLINK_STREAM = "gs:downlink"
HEARTBEAT_KEY = "gs:heartbeat"
GROUP = "mission-control"
STREAM_MAX_LENGTH = 10_000

TYPE_IMAGE = "uplink.display_image"
TYPE_COMMAND = "uplink.command"
TYPE_STATUS = "job.status"
TYPE_PICTURE = "downlink.picture"


def job_message(job: sqlite3.Row) -> tuple[str, dict, bytes | None]:
    message = {
        "version": CONTRACT_VERSION,
        "job_id": job["id"],
        "attempt": job["attempt"],
        "priority": job["priority"],
        "created_at": job["created_at"],
        "dispatched_at": job["dispatched_at"],
        "deadline": job["deadline_at"],
    }
    if job["kind"] == "image":
        message.update(display=display.DESCRIPTION, size=job["size"], sha256=job["sha256"])
        return TYPE_IMAGE, message, bytes(job["payload"])
    message.update(command=job["command"], args=json.loads(job["args"]), data_bytes=job["size"])
    return TYPE_COMMAND, message, None


def parse_entry(fields: dict) -> tuple[str, dict, bytes | None]:
    def text(key: str) -> str:
        value = fields.get(key.encode(), fields.get(key))
        if value is None:
            raise ValueError(f"entry has no {key!r} field")
        return value.decode() if isinstance(value, bytes) else str(value)

    body = json.loads(text("json"))
    if not isinstance(body, dict):
        raise ValueError("json field is not an object")
    payload = fields.get(b"payload", fields.get("payload"))
    if isinstance(payload, str):
        payload = payload.encode("latin-1")
    return text("type"), body, payload


class Bus:
    def __init__(self, client: redis.Redis, consumer: str) -> None:
        self.client = client
        self.consumer = consumer

    def ensure_groups(self) -> None:
        for stream in (STATUS_STREAM, DOWNLINK_STREAM):
            try:
                self.client.xgroup_create(stream, GROUP, id="0", mkstream=True)
            except redis.ResponseError as exc:
                if "BUSYGROUP" not in str(exc):
                    raise

    def publish_job(self, kind: str, message: dict, payload: bytes | None) -> str:
        fields: dict = {"type": kind, "json": json.dumps(message, sort_keys=True)}
        if payload is not None:
            fields["payload"] = payload
        entry_id = self.client.xadd(JOBS_STREAM, fields, maxlen=STREAM_MAX_LENGTH, approximate=True)
        return entry_id.decode() if isinstance(entry_id, bytes) else str(entry_id)

    def heartbeat(self) -> dict | None:
        raw = self.client.get(HEARTBEAT_KEY)
        if raw is None:
            return None
        body = json.loads(raw)
        return body if isinstance(body, dict) else None

    def read(self, block_ms: int | None, pending: bool = False) -> list[tuple[str, str, dict]]:
        start = "0" if pending else ">"
        response = self.client.xreadgroup(
            GROUP,
            self.consumer,
            {STATUS_STREAM: start, DOWNLINK_STREAM: start},
            count=50,
            block=None if pending else block_ms,
        )
        entries = []
        for stream, items in response or []:
            name = stream.decode() if isinstance(stream, bytes) else stream
            for entry_id, fields in items:
                if fields is None:
                    fields = {}
                eid = entry_id.decode() if isinstance(entry_id, bytes) else entry_id
                entries.append((name, eid, fields))
        return entries

    def ack(self, stream: str, entry_id: str) -> None:
        self.client.xack(stream, GROUP, entry_id)


def station_status(bus: Bus, now: dt.datetime, max_age_seconds: float) -> dict:
    try:
        beat = bus.heartbeat()
    except (redis.RedisError, ValueError) as exc:
        return {"online": False, "last_seen": None, "info": None, "error": f"Can't reach Redis: {exc}"}
    if beat is None:
        return {"online": False, "last_seen": None, "info": None, "error": None}
    at = beat.get("at")
    try:
        seen = parse_iso(at) if isinstance(at, str) else None
    except ValueError:
        seen = None
    online = seen is not None and (now - seen).total_seconds() <= max_age_seconds
    return {"online": online, "last_seen": at if seen else None, "info": beat, "error": None}
