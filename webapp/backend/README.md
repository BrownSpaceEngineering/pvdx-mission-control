# Mission control backend

FastAPI app. Students submit display images without an account. The team logs
in to review images, send uplink commands and mark passes. Jobs go to the
ground station over Redis; see `ground_station/README.md` for the messages.

## Running

Needs Redis (`brew install redis && redis-server`).

```sh
uv sync
uv run python manage.py create-user <username>   # team accounts; prompts for a password
uv run python main.py                            # http://127.0.0.1:8000
uv run pytest
```

Run the mock ground station from `ground_station/` so jobs have somewhere to
go. Open the site as `localhost` in the browser, not `127.0.0.1`: the login
cookie is only sent when the site and the API share a host name.

## Settings

Environment variables; all optional.

| Variable | Default | |
|---|---|---|
| `SQLITE_DB_PATH` | `mission_control.db` | |
| `REDIS_URL` | `redis://localhost:6379/0` | |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated frontend addresses |
| `HOST`, `PORT` | `127.0.0.1`, `8000` | Use `HOST=0.0.0.0` in a container |
| `COOKIE_SECURE` | `false` | Set to `true` behind HTTPS |
| `SESSION_HOURS` | `12` | |
| `SUBMISSIONS_PER_HOUR` | `10` | Per connection |
| `IMAGE_EXPIRY_HOURS`, `COMMAND_EXPIRY_MINUTES` | `72`, `120` | Unsent jobs expire after this |
| `DISPATCH_DEADLINE_SECONDS` | `30` | The ground station must start a job within this |
| `STALL_AFTER_SECONDS`, `STALL_FAIL_SECONDS` | `60`, `300` | A sending job with no update is flagged, then failed |
| `PASS_MAX_MINUTES` | `20` | A pass ends by itself after this |
| `PASS_BYTE_BUDGET` | `0` | Approximate bytes per pass; 0 means no limit |
| `ALLOW_TURN_OFF_TRANSMIT` | `false` | Leave off until the team knows how transmit comes back on |
| `FAKE_TELEMETRY` | `true` | Placeholder telemetry for the PVDX page |

## How a job moves

Images start as `pending_review`. The team approves them (`queued`) or
rejects them. Team commands start `queued`. During a pass, while the ground
station's heartbeat is fresh, the dispatcher hands over one job at a time,
commands first (`sending`). The ground station reports back:

- **Images** end `delivered`, when PVDX confirmed receipt.
- **Commands** end `transmitted`, because the command path has no acknowledgement.
- **Either** can end `failed`, and the team can retry it.

Jobs that wait too long become `expired`. Every action is in the audit log.

## Files

| File | |
|---|---|
| `app.py` | App factory, telemetry and health endpoints |
| `api_public.py`, `api_auth.py`, `api_team.py` | Endpoints; every `/team` route requires a team login |
| `jobs.py`, `passes.py`, `downlinks.py` | Storage and job states |
| `dispatcher.py`, `bus.py` | Sending jobs and reading results over Redis |
| `commands_catalog.py` | The 13 uplink commands and their argument checks |
| `display.py` | Display format (256×64, 16 levels) and PNG previews |
| `auth.py`, `manage.py` | Team accounts and sessions |
