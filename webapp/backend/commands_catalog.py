from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

from settings import Settings

UINT16_MAX = 2**16 - 1
UINT32_MAX = 2**32 - 1
INT32_MAX = 2**31 - 1
FLOAT32_MAX = 3.4028234663852886e38

PICTURE_LEAD_SECONDS = 60


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str
    help: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[tuple[int, str], ...] = ()
    default: object = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "help": self.help,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "choices": [{"value": v, "label": label} for v, label in self.choices],
            "default": self.default,
        }


@dataclass(frozen=True)
class Command:
    name: str
    label: str
    data_bytes: int
    fields: tuple[Field, ...] = ()
    fixed_args: tuple[tuple[str, object], ...] = ()
    risky: bool = False
    available: bool = True
    unavailable_reason: str = ""
    note: str = ""


_DEVICE = Field(
    "device",
    "Device number",
    "int",
    help="Device numbers aren't confirmed yet; check with flight software.",
    minimum=0,
    maximum=UINT16_MAX,
)


def _angle(name: str, label: str, maximum: float) -> Field:
    return Field(name, label, "float", minimum=0, maximum=maximum)


COMMANDS: tuple[Command, ...] = (
    Command(
        "set_device_enabled",
        "Set device as enabled/disabled",
        3,
        (_DEVICE, Field("enabled", "Enabled", "bool", default=True)),
        risky=True,
    ),
    Command(
        "set_device_broken",
        "Set device as broken/unbroken",
        3,
        (_DEVICE, Field("broken", "Broken", "bool", default=True)),
        risky=True,
    ),
    Command(
        "update_display",
        "Update display",
        8192,
        available=False,
        unavailable_reason=(
            "Display images go through the review queue: they're submitted on the "
            "Learn page and approved here."
        ),
    ),
    Command(
        "sleep_transmit",
        "Sleep transmit",
        4,
        (Field("seconds", "Seconds to stop transmitting", "int", minimum=1, maximum=UINT32_MAX),),
        risky=True,
    ),
    Command(
        "turn_off_transmit",
        "Turn off transmit",
        0,
        risky=True,
        unavailable_reason=(
            "No command turns transmit back on, so this stays disabled until the team "
            "confirms how PVDX recovers. Set ALLOW_TURN_OFF_TRANSMIT=1 to enable it."
        ),
    ),
    Command(
        "reboot",
        "Reboot",
        1,
        fixed_args=(("flag", 1),),
        risky=True,
        note="Sends the reboot flag as 1.",
    ),
    Command(
        "take_picture",
        "Take picture",
        4,
        (
            Field(
                "timestamp",
                "When to take the picture",
                "unix_time",
                help="Unix time in seconds (UTC). Must still be a minute away when it's sent.",
            ),
        ),
    ),
    Command(
        "send_pictures",
        "Send pictures",
        4,
        (Field("count", "Number of pictures", "int", minimum=1, maximum=INT32_MAX, default=1),),
    ),
    Command(
        "set_kepler_coefficients",
        "Set Kepler coefficients",
        24,
        (
            _angle("inclination", "Inclination (degrees)", 180),
            _angle("raan", "RAAN (degrees)", 360),
            Field("eccentricity", "Eccentricity", "float", minimum=0, maximum=0.999999),
            _angle("argument_of_perigee", "Argument of perigee (degrees)", 360),
            _angle("mean_anomaly", "Mean anomaly (degrees)", 360),
            Field("mean_motion", "Mean motion (revolutions per day)", "float", minimum=0.1, maximum=20),
        ),
        risky=True,
        note="Field order is assumed from the repo's ADCS format; confirm with flight software.",
    ),
    Command(
        "set_unix_time",
        "Set Unix Time",
        4,
        fixed_args=(("at_transmission", True),),
        note="The ground station fills in the time when it transmits, so a queued command can't set a stale time.",
    ),
    Command(
        "set_adcs_opmode",
        "Set ADCS Opmode",
        2,
        (
            Field(
                "mode",
                "Mode",
                "choice",
                choices=((0, "Point (default)"), (1, "Detumble only")),
                default=0,
            ),
        ),
        risky=True,
    ),
    Command(
        "adcs_update_parameters",
        "ADCS Update Parameters",
        36,
        available=False,
        unavailable_reason=(
            "The field layout isn't known yet: the team's table says 36 bytes, "
            "but the repo's ADCS format is 28."
        ),
    ),
    Command(
        "set_power_mode",
        "Set power mode",
        2,
        (
            Field(
                "mode",
                "Power mode number",
                "int",
                help="Power mode values aren't confirmed yet.",
                minimum=0,
                maximum=UINT16_MAX,
            ),
        ),
        risky=True,
    ),
)

_BY_NAME = {c.name: c for c in COMMANDS}


def find(name: str) -> Command | None:
    return _BY_NAME.get(name)


def is_available(command: Command, settings: Settings) -> bool:
    if command.name == "turn_off_transmit":
        return settings.allow_turn_off_transmit
    return command.available


def unavailable_reason(command: Command, settings: Settings) -> str:
    return "" if is_available(command, settings) else command.unavailable_reason


def to_dict(command: Command, settings: Settings) -> dict:
    return {
        "name": command.name,
        "label": command.label,
        "data_bytes": command.data_bytes,
        "fields": [f.to_dict() for f in command.fields],
        "risky": command.risky,
        "available": is_available(command, settings),
        "unavailable_reason": unavailable_reason(command, settings),
        "note": command.note,
    }


def _number(f: Field, value: object, integer: bool) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{f.label} must be a number")
    if not math.isfinite(value):
        raise ValueError(f"{f.label} must be a finite number")
    if integer:
        if isinstance(value, float):
            if not value.is_integer():
                raise ValueError(f"{f.label} must be a whole number")
            value = int(value)
    else:
        value = float(value)
        if abs(value) > FLOAT32_MAX:
            raise ValueError(f"{f.label} is too large")
    if f.minimum is not None and value < f.minimum:
        raise ValueError(f"{f.label} must be at least {f.minimum:g}")
    if f.maximum is not None and value > f.maximum:
        raise ValueError(f"{f.label} must be at most {f.maximum:g}")
    return value


def _check_field(f: Field, value: object, now: dt.datetime) -> object:
    if f.kind == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{f.label} must be true or false")
        return value
    if f.kind == "int":
        return _number(f, value, integer=True)
    if f.kind == "float":
        return _number(f, value, integer=False)
    if f.kind == "choice":
        allowed = {v for v, _ in f.choices}
        if isinstance(value, bool) or value not in allowed:
            raise ValueError(f"{f.label} must be one of {sorted(allowed)}")
        return int(value)
    if f.kind == "unix_time":
        seconds = _number(Field(f.name, f.label, "int", minimum=0, maximum=UINT32_MAX), value, True)
        if seconds < now.timestamp() + PICTURE_LEAD_SECONDS:
            raise ValueError(f"{f.label} must be at least {PICTURE_LEAD_SECONDS} seconds in the future")
        return seconds
    raise ValueError(f"Unknown field kind {f.kind!r}")


def validate(command: Command, args: object, now: dt.datetime) -> dict:
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ValueError("Arguments must be an object")
    known = {f.name for f in command.fields}
    unexpected = sorted(set(args) - known)
    if unexpected:
        raise ValueError(f"Unexpected argument: {', '.join(unexpected)}")
    clean: dict = {}
    for f in command.fields:
        if f.name in args:
            value = args[f.name]
        elif f.default is not None:
            value = f.default
        else:
            raise ValueError(f"{f.label} is required")
        clean[f.name] = _check_field(f, value, now)
    clean.update(dict(command.fixed_args))
    return clean


def latest_send_time(command: Command, args: dict) -> dt.datetime | None:
    if command.name == "take_picture":
        return dt.datetime.fromtimestamp(args["timestamp"] - PICTURE_LEAD_SECONDS, dt.UTC)
    return None


def send_problem(name: str, args: dict, now: dt.datetime, settings: Settings) -> str | None:
    command = find(name)
    if command is None:
        return f"Unknown command {name!r}"
    if not is_available(command, settings):
        return f"{command.label} is disabled: {command.unavailable_reason}"
    limit = latest_send_time(command, args)
    if limit is not None and now > limit:
        return (
            f"The picture time is less than {PICTURE_LEAD_SECONDS} seconds away or has passed, "
            "so the command wasn't sent."
        )
    return None
