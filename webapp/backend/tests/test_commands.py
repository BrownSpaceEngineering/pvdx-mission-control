from __future__ import annotations

import time

import pytest

import commands_catalog as catalog

FUTURE = int(time.time()) + 3600

ELEMENTS = {
    "inclination": 51.6,
    "raan": 120.5,
    "eccentricity": 0.0007,
    "argument_of_perigee": 90,
    "mean_anomaly": 270,
    "mean_motion": 15.5,
}

ADCS = {
    "epoch": 2461013.52345678,
    **ELEMENTS,
    "b_star": 0.000034123,
    "rotation_0": 1,
    "rotation_1": -2,
    "rotation_2": 3,
}

VALID = {
    "set_device_enabled": ({"device": 3, "enabled": False}, "set_device_enabled"),
    "set_iv_curve_resolution": ({"sampling_resolution": 100}, None),
    "send_iv_curve": ({}, None),
    "set_transmit": ({"on": False}, "set_transmit"),
    "reboot": ({}, "reboot"),
    "take_picture": ({"timestamp": FUTURE}, None),
    "send_pictures": ({"count": 2}, None),
    "set_kepler_coefficients": (ELEMENTS, "set_kepler_coefficients"),
    "set_unix_time": ({}, None),
    "set_adcs_opmode": ({"mode": 1}, "set_adcs_opmode"),
    "set_power_mode": ({"mode": 2}, "set_power_mode"),
    "adcs_update_parameters": (ADCS, "adcs_update_parameters"),
}


def test_catalog_matches_the_team_table(team_client):
    entries = team_client.get("/team/commands/catalog").json()
    assert len(entries) == 13
    sizes = {e["label"]: e["data_bytes"] for e in entries}
    assert sizes == {
        "Set device as enabled/disabled": 3,
        "Update display": 8192,
        "Set IV Curve Resolution": 4,
        "Send IV Curve": 1,
        "Turn on/off transmit": 1,
        "Reboot": 1,
        "Take picture": 4,
        "Send pictures": 4,
        "Set Kepler coefficients": 24,
        "Set Unix Time": 4,
        "Set ADCS Opmode": 2,
        "ADCS Update Parameters": 40,
        "Set power mode": 2,
    }
    unavailable = {e["name"] for e in entries if not e["available"]}
    assert unavailable == {"update_display"}
    handling = {e["name"]: e["handling"] for e in entries}
    assert handling["update_display"] == "MRAM" and handling["send_iv_curve"] == "Direct"
    assert handling["reboot"] == ""


@pytest.mark.parametrize("name", sorted(VALID))
def test_each_command_can_be_queued(team_client, name):
    args, confirm = VALID[name]
    response = team_client.post("/team/commands", json={"command": name, "args": args, "confirm": confirm})
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["state"] == "queued" and job["kind"] == "command" and job["priority"] == 0


def test_fixed_arguments_are_added(team_client):
    reboot = team_client.post("/team/commands", json={"command": "reboot", "confirm": "reboot"}).json()
    assert reboot["args"] == {"flag": 1}
    clock = team_client.post("/team/commands", json={"command": "set_unix_time"}).json()
    assert clock["args"] == {"at_transmission": True}


def test_risky_commands_need_confirmation(team_client):
    response = team_client.post("/team/commands", json={"command": "reboot"})
    assert response.status_code == 422 and "type reboot to confirm" in response.json()["detail"]
    wrong = team_client.post("/team/commands", json={"command": "reboot", "confirm": "Reboot!"})
    assert wrong.status_code == 422


@pytest.mark.parametrize(
    ("name", "args", "message"),
    [
        ("set_adcs_opmode", {"mode": 2}, "must be one of"),
        ("set_iv_curve_resolution", {"sampling_resolution": 0}, "at least"),
        ("set_iv_curve_resolution", {"sampling_resolution": 2**32}, "at most"),
        ("set_iv_curve_resolution", {"sampling_resolution": 1.5}, "whole number"),
        ("set_power_mode", {"mode": 0}, "must be one of"),
        ("set_power_mode", {"mode": 4}, "must be one of"),
        ("set_transmit", {"on": 1}, "true or false"),
        ("send_iv_curve", {"count": 1}, "Unexpected argument"),
        ("set_device_enabled", {"device": 1, "enabled": "yes"}, "true or false"),
        ("set_device_enabled", {"device": 1, "enabled": True, "extra": 1}, "Unexpected argument"),
        ("send_pictures", {"count": True}, "must be a number"),
        ("take_picture", {"timestamp": int(time.time()) - 10}, "in the future"),
        ("set_kepler_coefficients", {"inclination": 200}, "at most"),
        ("adcs_update_parameters", {**ADCS, "epoch": 25338.52345678}, "at least"),
        ("adcs_update_parameters", {**ADCS, "rotation_1": 128}, "at most"),
        ("adcs_update_parameters", {**ADCS, "rotation_2": 0.5}, "whole number"),
        ("adcs_update_parameters", {**ADCS, "eccentricity": 1}, "at most"),
        ("adcs_update_parameters", {**ADCS, "bdot_only": 1}, "true or false"),
        ("adcs_update_parameters", {k: v for k, v in ADCS.items() if k != "b_star"}, "is required"),
    ],
)
def test_bad_arguments_are_refused(team_client, name, args, message):
    confirm = name if catalog.find(name).risky else None
    response = team_client.post("/team/commands", json={"command": name, "args": args, "confirm": confirm})
    assert response.status_code == 422
    assert message in response.json()["detail"]


@pytest.mark.parametrize("name", ["update_display", "turn_off_transmit", "sleep_transmit", "take_iv_curve", "nope"])
def test_unavailable_commands_are_refused(team_client, name):
    response = team_client.post("/team/commands", json={"command": name, "confirm": name})
    assert response.status_code == 422


def test_transmit_can_be_turned_off_and_back_on(team_client):
    off = team_client.post("/team/commands", json={"command": "set_transmit", "args": {"on": False}, "confirm": "set_transmit"})
    on = team_client.post("/team/commands", json={"command": "set_transmit", "args": {"on": True}, "confirm": "set_transmit"})
    assert off.status_code == on.status_code == 201
    assert off.json()["args"] == {"on": False} and on.json()["args"] == {"on": True}


def test_picture_command_expires_before_its_time(team_client):
    job = team_client.post("/team/commands", json={"command": "take_picture", "args": {"timestamp": FUTURE}}).json()
    assert job["expires_at"] < time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(FUTURE))


def test_commands_are_audited(team_client):
    team_client.post("/team/commands", json={"command": "send_pictures", "args": {"count": 1}})
    entries = team_client.get("/team/audit").json()
    created = [e for e in entries if e["action"] == "command.created"]
    assert created and created[0]["actor"] == "ops" and created[0]["detail"]["command"] == "send_pictures"


def test_adcs_parameters_keep_the_epoch_exact_and_default_the_flags(team_client):
    job = team_client.post(
        "/team/commands", json={"command": "adcs_update_parameters", "args": ADCS, "confirm": "adcs_update_parameters"}
    ).json()
    assert job["args"]["epoch"] == 2461013.52345678
    flags = ("flip_x", "flip_y", "flip_z", "bdot_only", "magnetorquers_off")
    assert all(job["args"][name] is False for name in flags)
