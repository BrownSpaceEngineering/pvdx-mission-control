from __future__ import annotations

import argparse
import logging
import os
import signal
import threading

import redis

from mock_station import MODES, MockConfig, MockGroundStation


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mock PVDX ground station.")
    parser.add_argument("--redis-url", default=os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    parser.add_argument("--mode", choices=MODES, default=os.getenv("MOCK_MODE", "ok"))
    parser.add_argument("--fail-rate", type=float, default=float(os.getenv("MOCK_FAIL_RATE", "0.3")))
    parser.add_argument("--bitrate", type=float, default=float(os.getenv("MOCK_BITRATE", "50000")))
    parser.add_argument("--picture-delay", type=float, default=2.0)
    sub = parser.add_subparsers(dest="action")
    emit = sub.add_parser("emit-picture", help="publish simulated pictures and exit")
    emit.add_argument("--count", type=int, default=1)
    args = parser.parse_args(argv)

    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(name)s %(message)s")
    client = redis.Redis.from_url(args.redis_url)
    station = MockGroundStation(
        client,
        MockConfig(
            mode=args.mode,
            fail_rate=args.fail_rate,
            bitrate=args.bitrate,
            picture_delay=args.picture_delay,
        ),
    )

    if args.action == "emit-picture":
        for _ in range(args.count):
            print(station.emit_picture())
        return 0

    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    station.run(stop)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
