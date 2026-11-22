from __future__ import annotations

import asyncio
import logging
import math
import random
from contextlib import asynccontextmanager

import redis
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import api_auth
import api_public
import api_team
import db
from bus import Bus
from deps import require_team
from dispatcher import Dispatcher
from jobs import JobError
from redis_config import (
    delete_cache,
    get_all_telemetry,
    get_cache,
    redis_client,
    set_cache,
    set_telemetry,
)
from settings import Settings, load_settings

log = logging.getLogger(__name__)

_fake_uptime = 0


async def _fake_telemetry_loop() -> None:
    global _fake_uptime
    while True:
        _fake_uptime += 5
        t = _fake_uptime
        battery = max(0.0, min(100.0, round(85 - (t / 7200) * 10 + math.sin(t / 180) * 3 + random.uniform(-0.3, 0.3), 1)))
        try:
            set_telemetry("battery", battery)
            set_telemetry("elevation", round(420 + math.sin(t / 600) * 15 + random.uniform(-0.2, 0.2), 2))
            set_telemetry("temperature", round(12 + math.sin(t / 300) * 28 + random.uniform(-1, 1), 1))
            set_telemetry("signal_rssi", round(-88 + random.uniform(-7, 7), 1))
            set_telemetry("uptime_seconds", t)
        except redis.RedisError as exc:
            log.debug("fake telemetry: %s", exc)
        await asyncio.sleep(5)


class CacheItem(BaseModel):
    key: str
    value: str
    expire_seconds: int = 3600


def create_app(settings: Settings | None = None, bus_client: redis.Redis | None = None) -> FastAPI:
    settings = settings or load_settings()
    db.init(settings.db_path)
    with db.connection(settings.db_path) as conn:
        client_key_secret = db.meta_secret(conn, "client_key_secret")
    bus = Bus(bus_client or redis.Redis.from_url(settings.redis_url), settings.consumer_name)
    dispatcher = Dispatcher(settings, bus)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks = []
        if settings.fake_telemetry:
            tasks.append(asyncio.create_task(_fake_telemetry_loop()))
        if settings.background_tasks:
            dispatcher.start()
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            if settings.background_tasks:
                dispatcher.stop()

    app = FastAPI(title="PVDX Mission Control Backend", version="1.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.bus = bus
    app.state.dispatcher = dispatcher
    app.state.client_key_secret = client_key_secret

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(JobError)
    async def job_error(request: Request, exc: JobError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})

    app.include_router(api_public.router)
    app.include_router(api_auth.router)
    app.include_router(api_team.router)

    @app.get("/")
    def root() -> dict:
        return {"message": "PVDX Mission Control Backend", "status": "running"}

    @app.get("/health")
    def health() -> dict:
        result = {"status": "alive"}
        try:
            redis_client.ping()
            result["redis"] = "connected"
        except redis.RedisError as exc:
            result["redis"] = f"error: {exc}"
        try:
            with db.connection(settings.db_path) as conn:
                conn.execute("SELECT 1")
            result["sqlite"] = "connected"
        except Exception as exc:
            result["sqlite"] = f"error: {exc}"
        return result

    @app.get("/telemetry")
    def telemetry() -> dict:
        data = get_all_telemetry()
        return {"telemetry": data, "stale": any(v is None for v in data.values())}

    team_only = [Depends(require_team)]

    @app.post("/dev/seed-telemetry", dependencies=team_only)
    def seed_telemetry() -> dict:
        global _fake_uptime
        _fake_uptime = 0
        for field, value in (
            ("battery", 85.0),
            ("elevation", 420.0),
            ("temperature", 12.0),
            ("signal_rssi", -88.0),
            ("uptime_seconds", 0),
        ):
            set_telemetry(field, value)
        return {"message": "Telemetry seeded with initial values"}

    @app.post("/cache/set", dependencies=team_only)
    def cache_set(item: CacheItem) -> dict:
        return {"message": f"Cache set for key '{item.key}'", "success": bool(set_cache(item.key, item.value, item.expire_seconds))}

    @app.get("/cache/get/{key}", dependencies=team_only)
    def cache_get(key: str) -> dict:
        value = get_cache(key)
        return {"key": key, "value": value} if value is not None else {"key": key, "value": None, "message": "Key not found"}

    @app.delete("/cache/delete/{key}", dependencies=team_only)
    def cache_delete(key: str) -> dict:
        return {"message": f"Cache deleted for key '{key}'", "success": bool(delete_cache(key))}

    return app
