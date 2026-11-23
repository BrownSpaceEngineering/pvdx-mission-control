from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import redis

CONTRACT_VERSION = 1
JOBS_STREAM = "gs:jobs"
STATUS_STREAM = "gs:status"
DOWNLINK_STREAM = "gs:downlink"
HEARTBEAT_KEY = "gs:heartbeat"
GROUP = "ground-station"
HEARTBEAT_EVERY_SECONDS = 5
HEARTBEAT_TTL_SECONDS = 15
STREAM_MAX_LENGTH = 10_000
IMAGE_OVERHEAD_BYTES = 128
COMMAND_OVERHEAD_BYTES = 24
MAX_SIMULATED_PICTURES = 10

MODES = ("ok", "fail", "flaky", "silent")

log = logging.getLogger("mock_station")


@dataclass
class MockConfig:
    mode: str = "ok"
    fail_rate: float = 0.3
    bitrate: float = 50_000
    time_scale: float = 1.0
    consumer: str = "mock-1"
    picture_delay: float = 2.0


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def checkerboard(index: int) -> bytes:
    levels = [((x // 8 + y // 8 + index) % 16) for y in range(64) for x in range(256)]
    return bytes((levels[i] << 4) | levels[i + 1] for i in range(0, len(levels), 2))


class MockGroundStation:
    def __init__(
        self,
        client: redis.Redis,
        config: MockConfig | None = None,
        rng: random.Random | None = None,
        clock: Callable[[], dt.datetime] = utcnow,
    ) -> None:
        if (config or MockConfig()).mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.client = client
        self.config = config or MockConfig()
        self.rng = rng or random.Random()
        self.clock = clock
        self.pictures_sent = 0
        self.iv_curves_sent = 0


    def beat(self) -> None:
        body = {
            "version": CONTRACT_VERSION,
            "at": self.clock().isoformat(),
            "station": "mock",
            "mode": self.config.mode,
        }
        self.client.set(HEARTBEAT_KEY, json.dumps(body), ex=HEARTBEAT_TTL_SECONDS)

    def status(self, job_id: str, attempt: int, state: str, **extra: object) -> None:
        body = {
            "version": CONTRACT_VERSION,
            "job_id": job_id,
            "attempt": attempt,
            "state": state,
            "at": self.clock().isoformat(),
            **extra,
        }
        self.client.xadd(
            STATUS_STREAM,
            {"type": "job.status", "json": json.dumps(body)},
            maxlen=STREAM_MAX_LENGTH,
            approximate=True,
        )

    def _emit_file(self, name: str, kind: str, fmt: str, payload: bytes, **extra: object) -> str:
        downlink_id = f"mock-{name}-{self.clock().strftime('%Y%m%dT%H%M%S')}"
        body = {
            "version": CONTRACT_VERSION,
            "downlink_id": downlink_id,
            "kind": kind,
            "format": fmt,
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "received_at": self.clock().isoformat(),
            "simulated": True,
            **extra,
        }
        self.client.xadd(
            DOWNLINK_STREAM,
            {"type": "downlink.file", "json": json.dumps(body), "payload": payload},
            maxlen=STREAM_MAX_LENGTH,
            approximate=True,
        )
        return downlink_id

    def emit_picture(self) -> str:
        self.pictures_sent += 1
        payload = checkerboard(self.pictures_sent)
        return self._emit_file(f"pic{self.pictures_sent}", "picture", "gray4", payload, width=256, height=64)

    def emit_iv_curve(self) -> str:
        self.iv_curves_sent += 1
        rows = ["voltage_v,current_a"]
        for step in range(21):
            voltage = step * 0.05
            rows.append(f"{voltage:.2f},{0.022 * (1 - voltage**8):.5f}")
        payload = ("\n".join(rows) + "\n").encode()
        return self._emit_file(f"iv{self.iv_curves_sent}", "iv_curve", "csv", payload)

    def _wait(self, seconds: float) -> None:
        if self.config.time_scale > 0:
            time.sleep(seconds * self.config.time_scale)

    def _outcome_fails(self) -> bool:
        if self.config.mode == "fail":
            return True
        if self.config.mode == "flaky":
            return self.rng.random() < self.config.fail_rate
        return False

    def handle(self, fields: dict) -> str:
        kind = fields.get(b"type", b"").decode(errors="replace")
        try:
            body = json.loads(fields.get(b"json", b""))
        except ValueError:
            log.warning("unreadable job entry")
            return "unreadable"
        if not isinstance(body, dict):
            return "unreadable"
        job_id, attempt = body.get("job_id"), body.get("attempt")
        if not isinstance(job_id, str) or not isinstance(attempt, int):
            return "unreadable"
        if body.get("version") != CONTRACT_VERSION:
            self.status(job_id, attempt, "failed", error=f"Unsupported contract version {body.get('version')!r}")
            return "unsupported_version"

        try:
            deadline = dt.datetime.fromisoformat(body["deadline"])
        except (KeyError, TypeError, ValueError):
            self.status(job_id, attempt, "failed", error="Job has no valid deadline; not sent.")
            return "no_deadline"
        if self.clock() > deadline:
            self.status(job_id, attempt, "failed", error="Deadline passed before the ground station started; not sent.")
            return "too_late"

        if kind == "uplink.display_image":
            return self._send_image(job_id, attempt, body, fields)
        if kind == "uplink.command":
            return self._send_command(job_id, attempt, body)
        self.status(job_id, attempt, "failed", error=f"Unknown job type {kind!r}")
        return "unknown_type"

    def _send_image(self, job_id: str, attempt: int, body: dict, fields: dict) -> str:
        payload = fields.get(b"payload")
        if (
            not isinstance(payload, bytes)
            or len(payload) != body.get("size")
            or hashlib.sha256(payload).hexdigest() != body.get("sha256")
        ):
            self.status(job_id, attempt, "failed", error="Image payload doesn't match its size and checksum")
            return "bad_payload"
        self.status(job_id, attempt, "accepted")
        seconds = (len(payload) + IMAGE_OVERHEAD_BYTES) * 8 / self.config.bitrate
        steps = 4
        for step in range(1, steps + 1):
            self._wait(seconds / steps)
            self.status(job_id, attempt, "sending", bytes_done=len(payload) * step // steps)
            if self.config.mode == "silent":
                return "went_silent"
        if self._outcome_fails():
            self.status(job_id, attempt, "failed", error="Simulated loss of the radio link (mock)")
            return "failed"
        self.status(job_id, attempt, "delivered")
        return "delivered"

    def _send_command(self, job_id: str, attempt: int, body: dict) -> str:
        self.status(job_id, attempt, "accepted")
        if self.config.mode == "silent":
            return "went_silent"
        data_bytes = body.get("data_bytes") if isinstance(body.get("data_bytes"), int) else 0
        self._wait((data_bytes + COMMAND_OVERHEAD_BYTES) * 8 / self.config.bitrate)
        if self._outcome_fails():
            self.status(job_id, attempt, "failed", error="Simulated transmit failure (mock)")
            return "failed"
        self.status(job_id, attempt, "transmitted")
        if body.get("command") == "send_iv_curve":
            self._wait(self.config.picture_delay)
            self.emit_iv_curve()
        if body.get("command") == "send_pictures":
            count = (body.get("args") or {}).get("count", 1)
            count = max(0, min(int(count), MAX_SIMULATED_PICTURES)) if isinstance(count, int) else 1
            self._wait(self.config.picture_delay)
            for _ in range(count):
                self.emit_picture()
        return "transmitted"


    def ensure_group(self) -> None:
        try:
            self.client.xgroup_create(JOBS_STREAM, GROUP, id="$", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def process_available(self, block_ms: int | None) -> int:
        handled = 0
        for start, block in (("0", None), (">", block_ms)):
            response = self.client.xreadgroup(
                GROUP, self.config.consumer, {JOBS_STREAM: start}, count=1, block=block
            )
            for _stream, items in response or []:
                for entry_id, fields in items:
                    outcome = self.handle(fields or {})
                    log.info("job entry %s: %s", entry_id, outcome)
                    self.client.xack(JOBS_STREAM, GROUP, entry_id)
                    handled += 1
        return handled

    def run(self, stop: threading.Event) -> None:
        self.ensure_group()
        self.beat()

        def heartbeat_loop() -> None:
            while not stop.wait(HEARTBEAT_EVERY_SECONDS):
                try:
                    self.beat()
                except redis.RedisError as exc:
                    log.warning("heartbeat failed: %s", exc)

        threading.Thread(target=heartbeat_loop, name="heartbeat", daemon=True).start()
        log.info("mock ground station running (mode=%s, %.0f bps)", self.config.mode, self.config.bitrate)
        while not stop.is_set():
            try:
                self.process_available(block_ms=1000)
            except redis.RedisError as exc:
                log.warning("redis error: %s", exc)
                stop.wait(2)
        with contextlib.suppress(redis.RedisError):
            self.client.delete(HEARTBEAT_KEY)
