from __future__ import annotations

import datetime as dt
import hashlib
import json

import fakeredis
import pytest

import mock_station as ms

IMAGE = bytes(range(256)) * 32


def station(mode: str = "ok", **overrides) -> tuple[ms.MockGroundStation, fakeredis.FakeRedis]:
    client = fakeredis.FakeRedis()
    config = ms.MockConfig(mode=mode, time_scale=0, picture_delay=0, **overrides)
    return ms.MockGroundStation(client, config), client


def image_entry(deadline: dt.datetime | None = None, payload: bytes = IMAGE, version: int = 1) -> dict:
    deadline = deadline or dt.datetime.now(dt.UTC) + dt.timedelta(seconds=30)
    body = {
        "version": version,
        "job_id": "job-1",
        "attempt": 1,
        "deadline": deadline.isoformat(),
        "display": {"width": 256, "height": 64, "bits_per_pixel": 4, "pixel_order": "high_nibble_first"},
        "size": len(IMAGE),
        "sha256": hashlib.sha256(IMAGE).hexdigest(),
    }
    return {b"type": b"uplink.display_image", b"json": json.dumps(body).encode(), b"payload": payload}


def command_entry(command: str, args: dict) -> dict:
    body = {
        "version": 1,
        "job_id": "job-2",
        "attempt": 3,
        "deadline": (dt.datetime.now(dt.UTC) + dt.timedelta(seconds=30)).isoformat(),
        "command": command,
        "args": args,
        "data_bytes": 4,
    }
    return {b"type": b"uplink.command", b"json": json.dumps(body).encode()}


def statuses(client) -> list[dict]:
    return [json.loads(fields[b"json"]) for _, fields in client.xrange(ms.STATUS_STREAM)]


def test_image_goes_through_sending_to_delivered():
    gs, client = station()
    assert gs.handle(image_entry()) == "delivered"
    states = [s["state"] for s in statuses(client)]
    assert states == ["accepted", "sending", "sending", "sending", "sending", "delivered"]
    assert statuses(client)[-2]["bytes_done"] == len(IMAGE)
    assert all(s["job_id"] == "job-1" and s["attempt"] == 1 and s["version"] == 1 for s in statuses(client))


def test_jobs_past_their_deadline_are_refused():
    gs, client = station()
    late = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
    assert gs.handle(image_entry(deadline=late)) == "too_late"
    [only] = statuses(client)
    assert only["state"] == "failed" and "not sent" in only["error"]


def test_corrupted_payload_is_refused():
    gs, client = station()
    assert gs.handle(image_entry(payload=IMAGE[:-1] + b"\x00")) == "bad_payload"
    assert statuses(client)[-1]["state"] == "failed"


def test_unknown_contract_version_is_refused():
    gs, client = station()
    assert gs.handle(image_entry(version=2)) == "unsupported_version"
    assert statuses(client)[-1]["state"] == "failed"


@pytest.mark.parametrize(("mode", "final"), [("fail", "failed"), ("silent", "sending")])
def test_failure_modes(mode, final):
    gs, client = station(mode)
    gs.handle(image_entry())
    assert statuses(client)[-1]["state"] == final


def test_commands_are_transmitted_not_delivered():
    gs, client = station()
    assert gs.handle(command_entry("set_unix_time", {"at_transmission": True})) == "transmitted"
    assert [s["state"] for s in statuses(client)] == ["accepted", "transmitted"]
    assert statuses(client)[0]["attempt"] == 3


def test_send_pictures_produces_downlinks():
    gs, client = station()
    gs.handle(command_entry("send_pictures", {"count": 2}))
    pictures = client.xrange(ms.DOWNLINK_STREAM)
    assert len(pictures) == 2
    body = json.loads(pictures[0][1][b"json"])
    payload = pictures[0][1][b"payload"]
    assert body["format"] == "gray4" and body["size"] == len(payload) == 8192
    assert body["sha256"] == hashlib.sha256(payload).hexdigest() and body["simulated"] is True


def test_heartbeat_expires():
    gs, client = station()
    gs.beat()
    assert json.loads(client.get(ms.HEARTBEAT_KEY))["station"] == "mock"
    assert 0 < client.ttl(ms.HEARTBEAT_KEY) <= ms.HEARTBEAT_TTL_SECONDS


def test_loop_acknowledges_what_it_handles():
    gs, client = station()
    gs.ensure_group()
    client.xadd(ms.JOBS_STREAM, image_entry())
    assert gs.process_available(block_ms=None) == 1
    assert client.xpending(ms.JOBS_STREAM, ms.GROUP)["pending"] == 0
    assert gs.process_available(block_ms=None) == 0


def test_send_iv_curve_produces_a_csv_downlink():
    gs, client = station()
    gs.handle(command_entry("send_iv_curve", {}))
    [(_, fields)] = client.xrange(ms.DOWNLINK_STREAM)
    body = json.loads(fields[b"json"])
    assert fields[b"type"] == b"downlink.file"
    assert body["kind"] == "iv_curve" and body["format"] == "csv"
    assert fields[b"payload"].startswith(b"voltage_v,current_a\n")
    assert body["sha256"] == hashlib.sha256(fields[b"payload"]).hexdigest()
