from __future__ import annotations

import datetime as dt
import hashlib
import json

import pytest
import redis

import bus as bus_module
import db
from tests.conftest import heartbeat, image_bytes, picture_entry, status_entry

HEADERS = {"Content-Type": "application/octet-stream"}


def approved_image(client, team_client, seed: int = 0) -> str:
    job_id = client.post("/public/submissions", content=image_bytes(seed), headers=HEADERS).json()["id"]
    assert team_client.post(f"/team/jobs/{job_id}/approve").status_code == 200
    return job_id


def job(team_client, job_id: str) -> dict:
    return team_client.get(f"/team/jobs/{job_id}").json()


def ready(team_client, redis_client, dispatcher, **pass_options) -> None:
    assert team_client.post("/team/pass/start", json=pass_options or None).status_code == 200
    heartbeat(redis_client)
    dispatcher.bus.ensure_groups()


def deliver(redis_client, dispatcher, *entries: dict) -> None:
    for entry in entries:
        redis_client.xadd(bus_module.STATUS_STREAM, entry)
    dispatcher.consume_once(block_ms=None)


def test_nothing_goes_out_without_a_pass_and_a_ground_station(client, team_client, redis_client, dispatcher):
    job_id = approved_image(client, team_client)
    assert dispatcher.tick() == "no_pass"
    team_client.post("/team/pass/start")
    assert dispatcher.tick() == "ground_station_offline"
    heartbeat(redis_client, db.utcnow() - dt.timedelta(minutes=5))
    assert dispatcher.tick() == "ground_station_offline"
    heartbeat(redis_client)
    assert dispatcher.tick() == "dispatched"
    assert dispatcher.tick() == "busy"

    sent = job(team_client, job_id)
    assert sent["state"] == "sending" and sent["attempt"] == 1

    [(_, fields)] = redis_client.xrange(bus_module.JOBS_STREAM)
    assert fields[b"type"] == b"uplink.display_image"
    message = json.loads(fields[b"json"])
    assert message["job_id"] == job_id and message["attempt"] == 1 and message["version"] == 1
    assert message["display"] == {"width": 256, "height": 64, "bits_per_pixel": 4, "pixel_order": "high_nibble_first"}
    assert fields[b"payload"] == image_bytes()
    assert message["sha256"] == hashlib.sha256(image_bytes()).hexdigest()
    assert message["deadline"] > message["dispatched_at"]


def test_status_updates_take_an_image_to_delivered(client, team_client, redis_client, dispatcher):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)
    dispatcher.tick()
    deliver(redis_client, dispatcher, status_entry(job_id, 1, "accepted"), status_entry(job_id, 1, "sending", bytes_done=4096))
    assert job(team_client, job_id)["bytes_done"] == 4096
    deliver(redis_client, dispatcher, status_entry(job_id, 1, "delivered"))
    done = job(team_client, job_id)
    assert done["state"] == "delivered" and done["bytes_done"] == 8192
    assert client.get(f"/public/submissions/{job_id}").json()["status_text"] == "Delivered to PVDX"
    assert redis_client.xpending(bus_module.STATUS_STREAM, bus_module.GROUP)["pending"] == 0
    assert dispatcher.tick() == "idle"


def test_odd_statuses_are_ignored(client, team_client, redis_client, dispatcher):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)
    dispatcher.tick()
    handle = dispatcher.handle_entry
    stream = bus_module.STATUS_STREAM
    assert handle(stream, status_entry(job_id, 7, "delivered")) == "stale_attempt"
    assert handle(stream, status_entry("nope", 1, "delivered")) == "unknown_job"
    assert handle(stream, status_entry(job_id, 1, "exploded")) == "invalid"
    v2 = {b"type": b"job.status", b"json": json.dumps({"version": 2, "job_id": job_id}).encode()}
    assert handle(stream, v2) == "unsupported_version"
    assert handle(stream, {b"type": b"job.status", b"json": b"{not json"}) == "unreadable"
    assert job(team_client, job_id)["state"] == "sending"


def test_commands_go_before_images(client, team_client, redis_client, dispatcher):
    image_id = approved_image(client, team_client)
    command = team_client.post("/team/commands", json={"command": "send_pictures", "args": {"count": 1}}).json()
    ready(team_client, redis_client, dispatcher)
    assert dispatcher.tick() == "dispatched"
    assert job(team_client, command["id"])["state"] == "sending"
    assert job(team_client, image_id)["state"] == "queued"
    [(_, fields)] = redis_client.xrange(bus_module.JOBS_STREAM)
    message = json.loads(fields[b"json"])
    assert fields[b"type"] == b"uplink.command" and b"payload" not in fields
    assert message["command"] == "send_pictures" and message["args"] == {"count": 1}

    deliver(redis_client, dispatcher, status_entry(command["id"], 1, "transmitted"))
    assert job(team_client, command["id"])["state"] == "transmitted"
    assert dispatcher.tick() == "dispatched"
    assert job(team_client, image_id)["state"] == "sending"


def test_unpicked_job_fails_then_retries_as_a_new_attempt(client, team_client, redis_client, dispatcher, settings):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)
    dispatcher.tick()

    later = db.utcnow() + dt.timedelta(seconds=settings.dispatch_deadline_seconds + 10)
    dispatcher.clock = lambda: later
    heartbeat(redis_client, later)
    assert dispatcher.tick() == "idle"
    failed = job(team_client, job_id)
    assert failed["state"] == "failed" and "wasn't sent" in failed["error"]

    assert team_client.post(f"/team/jobs/{job_id}/retry").json()["state"] == "queued"
    assert dispatcher.tick() == "dispatched"
    assert job(team_client, job_id)["attempt"] == 2
    assert dispatcher.handle_entry(bus_module.STATUS_STREAM, status_entry(job_id, 1, "delivered")) == "stale_attempt"


def test_late_status_corrects_a_deadline_failure(client, team_client, redis_client, dispatcher, settings):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)
    dispatcher.tick()
    later = db.utcnow() + dt.timedelta(seconds=settings.dispatch_deadline_seconds + 10)
    dispatcher.clock = lambda: later
    dispatcher.tick()
    assert job(team_client, job_id)["state"] == "failed"
    deliver(redis_client, dispatcher, status_entry(job_id, 1, "delivered"))
    assert job(team_client, job_id)["state"] == "delivered"


def test_waiting_jobs_expire(team_client, redis_client, dispatcher, settings):
    command = team_client.post("/team/commands", json={"command": "send_pictures", "args": {"count": 1}}).json()
    dispatcher.clock = lambda: db.utcnow() + dt.timedelta(minutes=settings.command_expiry_minutes + 1)
    dispatcher.tick()
    assert job(team_client, command["id"])["state"] == "expired"
    assert team_client.post(f"/team/jobs/{command['id']}/cancel").status_code == 409


def test_commands_disabled_after_queueing_are_not_sent(team_client, redis_client, dispatcher, monkeypatch):
    import dataclasses

    import commands_catalog

    queued = team_client.post("/team/commands", json={"command": "send_iv_curve"}).json()
    ready(team_client, redis_client, dispatcher)
    original = commands_catalog.find
    monkeypatch.setattr(commands_catalog, "find", lambda name: dataclasses.replace(original(name), available=False))
    assert dispatcher.tick() == "not_sendable"
    failed = job(team_client, queued["id"])
    assert failed["state"] == "failed" and "disabled" in failed["error"]
    assert redis_client.xlen(bus_module.JOBS_STREAM) == 0


def test_images_sent_as_a_command_end_transmitted(client, team_client, redis_client, dispatcher):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)
    dispatcher.tick()
    deliver(redis_client, dispatcher, status_entry(job_id, 1, "transmitted"))
    assert job(team_client, job_id)["state"] == "transmitted"
    assert client.get(f"/public/submissions/{job_id}").json()["status_text"] == "Sent to PVDX (not confirmed)"


def test_byte_budget_holds_jobs_for_the_next_pass(client, team_client, redis_client, dispatcher):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher, byte_budget=1000)
    assert dispatcher.tick() == "over_budget"
    assert job(team_client, job_id)["state"] == "queued"


def test_passes_end_by_themselves(team_client, dispatcher):
    team_client.post("/team/pass/start", json={"minutes": 1})
    assert team_client.get("/team/overview").json()["pass"] is not None
    dispatcher.clock = lambda: db.utcnow() + dt.timedelta(minutes=2)
    assert dispatcher.tick() == "no_pass"
    assert team_client.get("/team/overview").json()["pass"] is None
    assert team_client.post("/team/pass/end").status_code == 409


def test_ending_a_pass_stops_sending(client, team_client, redis_client, dispatcher):
    approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)
    assert team_client.post("/team/pass/end").status_code == 200
    assert dispatcher.tick() == "no_pass"


def test_publish_failure_puts_the_job_back(client, team_client, redis_client, dispatcher, monkeypatch):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)

    def broken(*_args, **_kwargs):
        raise redis.ConnectionError("Redis went away")

    monkeypatch.setattr(dispatcher.bus, "publish_job", broken)
    assert dispatcher.tick() == "publish_failed"
    back = job(team_client, job_id)
    assert back["state"] == "queued" and "Redis went away" in back["error"]
    assert team_client.get("/team/overview").json()["pass"]["bytes_sent"] == 0


def test_stalled_jobs_are_flagged(client, team_client, redis_client, dispatcher, settings):
    job_id = approved_image(client, team_client)
    ready(team_client, redis_client, dispatcher)
    dispatcher.tick()
    dispatcher.clock = lambda: db.utcnow() - dt.timedelta(seconds=settings.stall_after_seconds + 30)
    deliver(redis_client, dispatcher, status_entry(job_id, 1, "sending", bytes_done=100))
    assert job(team_client, job_id)["stalled"] is True
    overview = team_client.get("/team/overview").json()
    assert overview["in_flight"]["id"] == job_id and overview["ground_station"]["online"] is True


def test_a_job_that_goes_quiet_stops_blocking_the_queue(client, team_client, redis_client, dispatcher, settings):
    stuck = approved_image(client, team_client, seed=1)
    waiting = approved_image(client, team_client, seed=2)
    ready(team_client, redis_client, dispatcher)
    dispatcher.tick()
    deliver(redis_client, dispatcher, status_entry(stuck, 1, "accepted"))
    assert dispatcher.tick() == "busy"

    later = db.utcnow() + dt.timedelta(seconds=settings.stall_fail_seconds + 1)
    dispatcher.clock = lambda: later
    heartbeat(redis_client, later)
    assert dispatcher.tick() == "dispatched"
    failed = job(team_client, stuck)
    assert failed["state"] == "failed" and "may or may not have received it" in failed["error"]
    assert job(team_client, waiting)["state"] == "sending"


def test_pictures_from_pvdx_are_stored_and_previewed(team_client, redis_client, dispatcher):
    dispatcher.bus.ensure_groups()
    picture = bytes(range(256)) * 32
    redis_client.xadd(bus_module.DOWNLINK_STREAM, picture_entry("pic-1", picture))
    redis_client.xadd(bus_module.DOWNLINK_STREAM, picture_entry("pic-1", picture))
    redis_client.xadd(bus_module.DOWNLINK_STREAM, picture_entry("pic-2", picture, sha256="0" * 64))
    redis_client.xadd(bus_module.DOWNLINK_STREAM, picture_entry("../etc", picture))
    assert dispatcher.consume_once(block_ms=None) == 4

    listed = team_client.get("/team/downlinks").json()
    assert [d["id"] for d in listed] == ["pic-1"]
    assert listed[0]["previewable"] is True
    png = team_client.get("/team/downlinks/pic-1/image.png")
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
    assert team_client.get("/team/downlinks/pic-1/raw").content == picture


def test_iv_curves_are_stored_without_a_preview(team_client, redis_client, dispatcher):
    dispatcher.bus.ensure_groups()
    curve = b"voltage_v,current_a\n0.0,0.021\n0.5,0.018\n"
    entry = picture_entry("iv-1", curve, kind="iv_curve", format="csv", width=None, height=None)
    redis_client.xadd(bus_module.DOWNLINK_STREAM, entry)
    redis_client.xadd(bus_module.DOWNLINK_STREAM, picture_entry("odd-1", curve, kind="telemetry"))
    dispatcher.consume_once(block_ms=None)
    listed = team_client.get("/team/downlinks").json()
    assert [(d["id"], d["kind"], d["previewable"]) for d in listed] == [("iv-1", "iv_curve", False)]
    assert team_client.get("/team/downlinks/iv-1/raw").content == curve


@pytest.mark.parametrize("state", ["queued", "pending_review"])
def test_cancel_waiting_jobs(client, team_client, state):
    job_id = client.post("/public/submissions", content=image_bytes(), headers=HEADERS).json()["id"]
    if state == "queued":
        team_client.post(f"/team/jobs/{job_id}/approve")
    assert team_client.post(f"/team/jobs/{job_id}/cancel").json()["state"] == "cancelled"
