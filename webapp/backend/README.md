# Backend

FastAPI backend for mission control. Students draw an image and submit it (no
account needed). Team members log in to approve or reject images, send
commands to PVDX and start passes. Anything approved goes into Redis, and the
ground station computer picks it up from there. The message format is in
`ground_station/README.md`.

## Setup

Start Redis first:

```sh
brew install redis
redis-server
```

Then:

```sh
uv sync
uv run python manage.py create-user <username>   # create a team account (prompts for a password)
uv run python main.py                            # runs on http://127.0.0.1:8000
```

Run the tests with `uv run pytest`.

To have jobs actually go somewhere, also run the mock ground station in
`ground_station/`.

Open the site at `localhost`, not `127.0.0.1`, or the login won't stick. The
cookie is only sent when the site and the API use the same host name.

## How jobs work

1. A student submits an image and it waits for review (`pending_review`).
2. A team member approves it (`queued`) or rejects it (`rejected`). Team
   commands skip review and go straight to `queued`.
3. Once a pass is started and the ground station is online, the backend sends
   jobs one at a time, commands first (`sending`).
4. The ground station reports the result:
   - Images end as `delivered` (PVDX confirmed receipt) or `transmitted`
     (sent, but not confirmed).
   - Commands end as `transmitted`, since commands aren't confirmed.
   - Anything can end as `failed`, and the team can retry it.

Jobs that wait too long without being sent become `expired`. Every action is
recorded in the audit log.

## Settings

All optional, set as environment variables. Defaults are in parentheses.

- `SQLITE_DB_PATH` (`mission_control.db`) - database file location
- `REDIS_URL` (`redis://localhost:6379/0`) - Redis location
- `CORS_ORIGINS` (`http://localhost:3000`) - frontend URLs allowed to call the API, comma separated
- `HOST`, `PORT` (`127.0.0.1`, `8000`) - use `HOST=0.0.0.0` in a container
- `COOKIE_SECURE` (`false`) - set to `true` when served over HTTPS
- `SESSION_HOURS` (`12`) - how long a team login lasts
- `SUBMISSIONS_PER_HOUR` (`10`) - image submissions allowed per person per hour
- `IMAGE_EXPIRY_HOURS`, `COMMAND_EXPIRY_MINUTES` (`72`, `120`) - unsent jobs expire after this
- `DISPATCH_DEADLINE_SECONDS` (`30`) - the ground station must start a job within this, or it won't send it
- `STALL_AFTER_SECONDS`, `STALL_FAIL_SECONDS` (`60`, `300`) - a sending job with no updates is marked stalled, then failed
- `PASS_MAX_MINUTES` (`20`) - passes end automatically after this
- `PASS_BYTE_BUDGET` (`0`) - approximate bytes allowed per pass, 0 means no limit
- `FAKE_TELEMETRY` (`true`) - placeholder telemetry for the PVDX page until real data is available

## Files

- `app.py` - app setup, plus the telemetry and health endpoints
- `api_public.py` - student endpoints (submit an image, check its status)
- `api_auth.py` - team login and logout
- `api_team.py` - team endpoints, all requiring a team login
- `jobs.py`, `passes.py`, `downlinks.py` - storage for jobs, passes and downlinked files
- `dispatcher.py`, `bus.py` - sends jobs to Redis and reads the results back
- `commands_catalog.py` - the 13 uplink commands and their arguments
- `display.py` - the display format (256x64, 16 grey levels) and PNG previews
- `auth.py`, `manage.py` - team accounts and sessions
