from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import threading
from collections.abc import Callable

import redis

import downlinks
import jobs
import passes
from bus import DOWNLINK_STREAM, STATUS_STREAM, TYPE_PICTURE, TYPE_STATUS, Bus, job_message, parse_entry, station_status
from db import audit, connection, transaction, utcnow
from settings import Settings

log = logging.getLogger(__name__)

DEADLINE_GRACE_SECONDS = 5


class Dispatcher:
    def __init__(
        self, settings: Settings, bus: Bus, clock: Callable[[], dt.datetime] = utcnow
    ) -> None:
        self.settings = settings
        self.bus = bus
        self.clock = clock
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []


    def tick(self) -> str:
        now = self.clock()
        with connection(self.settings.db_path) as conn:
            jobs.expire_due(conn, now)
            jobs.check_deadlines(conn, now, DEADLINE_GRACE_SECONDS, self.settings.stall_fail_seconds)
            station = station_status(self.bus, now, self.settings.heartbeat_max_age_seconds)

            with transaction(conn):
                active = passes.current(conn, now)
                if active is None:
                    return "no_pass"
                if not station["online"]:
                    return "ground_station_offline"
                if jobs.in_flight(conn) is not None:
                    return "busy"
                job = jobs.next_queued(conn)
                if job is None:
                    return "idle"
                problem = jobs.send_problem(job, now, self.settings)
                if problem:
                    jobs.fail(conn, job["id"], problem, "system", now)
                    return "not_sendable"
                cost = jobs.cost_bytes(job)
                if active["byte_budget"] and active["bytes_sent"] + cost > active["byte_budget"]:
                    return "over_budget"
                deadline = now + dt.timedelta(seconds=self.settings.dispatch_deadline_seconds)
                attempt = jobs.mark_dispatched(conn, job["id"], now, deadline, active["id"])
                if attempt is None:
                    return "busy"
                passes.add_bytes(conn, active["id"], cost)
                audit(conn, now, "system", "job.dispatched", job["id"], attempt=attempt, pass_id=active["id"])
                job = jobs.get(conn, job["id"])
                pass_id = active["id"]

            try:
                self.bus.publish_job(*job_message(job))
            except (redis.RedisError, OSError) as exc:
                log.warning("couldn't publish job %s: %s", job["id"], exc)
                with transaction(conn):
                    jobs.revert_dispatch(
                        conn, job["id"], attempt, f"Couldn't hand the job to the ground station: {exc}", now
                    )
                    passes.add_bytes(conn, pass_id, -cost)
                return "publish_failed"
        return "dispatched"


    def handle_entry(self, stream: str, fields: dict) -> str:
        try:
            kind, body, payload = parse_entry(fields)
        except (ValueError, UnicodeDecodeError) as exc:
            log.warning("unreadable %s entry: %s", stream, exc)
            return "unreadable"
        if body.get("version") != 1:
            return "unsupported_version"
        now = self.clock()
        with connection(self.settings.db_path) as conn:
            if stream == STATUS_STREAM and kind == TYPE_STATUS:
                return jobs.apply_status(conn, body, now)
            if stream == DOWNLINK_STREAM and kind == TYPE_PICTURE:
                with transaction(conn):
                    return downlinks.store(conn, body, payload, now)
        return "unknown_type"

    def consume_once(self, block_ms: int | None = 1000) -> int:
        handled = 0
        for pending in (True, False):
            for stream, entry_id, fields in self.bus.read(block_ms, pending=pending):
                try:
                    outcome = self.handle_entry(stream, fields)
                except sqlite3.OperationalError as exc:
                    log.warning("couldn't store %s %s yet: %s", stream, entry_id, exc)
                    continue
                except Exception:
                    log.exception("dropping %s entry %s", stream, entry_id)
                    outcome = "error"
                if outcome not in ("applied", "stored", "duplicate"):
                    log.info("%s entry %s: %s", stream, entry_id, outcome)
                self.bus.ack(stream, entry_id)
                handled += 1
        return handled


    def start(self) -> None:
        self._stop.clear()
        for target, name in ((self._dispatch_loop, "dispatcher"), (self._consume_loop, "status-consumer")):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=5)
        self._threads.clear()

    def _dispatch_loop(self) -> None:
        while not self._stop.is_set():
            try:
                outcome = self.tick()
                if outcome not in ("no_pass", "idle", "busy"):
                    log.info("dispatcher: %s", outcome)
            except Exception:
                log.exception("dispatcher round failed")
            self._stop.wait(1.0)

    def _consume_loop(self) -> None:
        groups_ready = False
        while not self._stop.is_set():
            try:
                if not groups_ready:
                    self.bus.ensure_groups()
                    groups_ready = True
                self.consume_once(block_ms=1000)
            except (redis.RedisError, OSError) as exc:
                log.warning("status consumer: %s", exc)
                groups_ready = False
                self._stop.wait(2.0)
            except Exception:
                log.exception("status consumer failed")
                self._stop.wait(2.0)
