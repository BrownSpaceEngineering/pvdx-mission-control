from __future__ import annotations

import os
from dataclasses import dataclass


def _text(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


def _number(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {raw!r}") from None


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false, got {raw!r}")


@dataclass(frozen=True)
class Settings:
    db_path: str = "mission_control.db"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: tuple[str, ...] = ("http://localhost:3000",)
    cookie_secure: bool = False
    session_hours: float = 12
    submissions_per_hour: int = 10
    image_expiry_hours: float = 72
    command_expiry_minutes: float = 120
    dispatch_deadline_seconds: float = 30
    stall_after_seconds: float = 60
    stall_fail_seconds: float = 300
    heartbeat_max_age_seconds: float = 15
    pass_max_minutes: float = 20
    pass_byte_budget: int = 0
    allow_turn_off_transmit: bool = False
    background_tasks: bool = True
    fake_telemetry: bool = True
    consumer_name: str = "backend"


def load_settings() -> Settings:
    origins = _text("CORS_ORIGINS", "http://localhost:3000")
    return Settings(
        db_path=_text("SQLITE_DB_PATH", "mission_control.db"),
        redis_url=_text("REDIS_URL", "redis://localhost:6379/0"),
        cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
        cookie_secure=_flag("COOKIE_SECURE", False),
        session_hours=_number("SESSION_HOURS", 12),
        submissions_per_hour=int(_number("SUBMISSIONS_PER_HOUR", 10)),
        image_expiry_hours=_number("IMAGE_EXPIRY_HOURS", 72),
        command_expiry_minutes=_number("COMMAND_EXPIRY_MINUTES", 120),
        dispatch_deadline_seconds=_number("DISPATCH_DEADLINE_SECONDS", 30),
        stall_after_seconds=_number("STALL_AFTER_SECONDS", 60),
        stall_fail_seconds=_number("STALL_FAIL_SECONDS", 300),
        heartbeat_max_age_seconds=_number("HEARTBEAT_MAX_AGE_SECONDS", 15),
        pass_max_minutes=_number("PASS_MAX_MINUTES", 20),
        pass_byte_budget=int(_number("PASS_BYTE_BUDGET", 0)),
        allow_turn_off_transmit=_flag("ALLOW_TURN_OFF_TRANSMIT", False),
        background_tasks=_flag("BACKGROUND_TASKS", True),
        fake_telemetry=_flag("FAKE_TELEMETRY", True),
        consumer_name=_text("REDIS_CONSUMER_NAME", "backend"),
    )
