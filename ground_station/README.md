# Ground station link

The web app never talks to the radio. It hands uplink jobs to the ground
station computer over Redis and reads back what happened. The ground station
software (CFDP, USLP and the radio, from gr-ccsds) reads and writes the
messages below. `main.py` is a mock in Python that reads and writes the same
messages and simulates the radio, for web app work.

```
Web app (FastAPI) ──gs:jobs──▶ ground station ──CFDP/SPP/USLP──▶ radio ──▶ PVDX
        ▲                          │
        └──gs:status, gs:downlink──┘   + gs:heartbeat key
```

## Running the mock

```sh
uv sync
uv run python main.py                 # succeed at everything
uv run python main.py --mode flaky    # fail about 30% of jobs
uv run python main.py --mode fail     # fail everything
uv run python main.py --mode silent   # accept jobs, then go quiet (tests "stalled")
uv run python main.py emit-picture --count 2   # pretend pictures came down
uv run pytest
```

It connects to `REDIS_URL` (default `redis://localhost:6379/0`) and simulates
timing at the bench flowgraph's 50,000 bits per second (`--bitrate`). "Send
pictures" makes it send back that many test pictures, and "Send IV Curve" an
IV curve.

## Message contract, version 1

Every stream entry has these fields:

| Field | Contents |
|---|---|
| `type` | Message type, as text |
| `json` | A JSON object; always includes `"version": 1` |
| `payload` | Raw bytes, only on messages that carry a file |

| Name | Kind | Direction |
|---|---|---|
| `gs:jobs` | stream | web app → ground station |
| `gs:status` | stream | ground station → web app |
| `gs:downlink` | stream | ground station → web app |
| `gs:heartbeat` | key | ground station → web app |

### `gs:jobs`: jobs to send

Read with consumer group `ground-station`; create it with
`XGROUP CREATE gs:jobs ground-station $ MKSTREAM`. Acknowledge each entry
with `XACK` once you've reported a final status, so a restart picks up an
unfinished job from the pending list.

The web app sends one job at a time, only while a team member has marked a
pass active and your heartbeat is fresh. Team commands go before student
images.

**Display image** (`type: uplink.display_image`, with `payload`):

```json
{
  "version": 1,
  "job_id": "3f2c…",
  "attempt": 1,
  "priority": 10,
  "created_at": "2026-11-20T17:50:01.123456Z",
  "dispatched_at": "2026-11-20T18:02:10.000000Z",
  "deadline": "2026-11-20T18:02:40.000000Z",
  "display": {"width": 256, "height": 64, "bits_per_pixel": 4, "pixel_order": "high_nibble_first"},
  "size": 8192,
  "sha256": "…"
}
```

The payload is the display bitmap: 256×64 pixels, 16 grey levels, 4 bits per
pixel, rows from the top, left to right, so 8,192 bytes. The left pixel of
each pair is in the high 4 bits; **this order isn't confirmed with flight
software yet.** Whether it goes up through CFDP or the `Update display`
command is the ground station's decision; the team hasn't settled it.

**Command** (`type: uplink.command`, no payload):

```json
{
  "version": 1,
  "job_id": "9a1d…",
  "attempt": 1,
  "priority": 0,
  "created_at": "…",
  "dispatched_at": "…",
  "deadline": "…",
  "command": "send_pictures",
  "args": {"count": 2},
  "data_bytes": 4
}
```

The web app only sends names and checked arguments. The ground station owns
the binary uplink format, including the command ID numbers.

| `command` | `args` | Team table |
|---|---|---|
| `set_device_enabled` | `device` (uint16), `enabled` (bool) | Set device as enabled/disabled, 3 bytes |
| `take_iv_curve` | `sampling_resolution` (uint32) | Take IV Curve, 4 bytes |
| `send_iv_curve` | none | Send IV Curve, 1 byte |
| `set_transmit` | `on` (bool) | Turn on/off transmit, 1 byte |
| `reboot` | `flag` (always 1) | Reboot, 1 byte |
| `take_picture` | `timestamp` (Unix seconds) | Take picture, 4 bytes |
| `send_pictures` | `count` (int32, at least 1) | Send pictures, 4 bytes |
| `set_kepler_coefficients` | `inclination`, `raan`, `eccentricity`, `argument_of_perigee`, `mean_anomaly`, `mean_motion` (floats) | Set Kepler coefficients, 24 bytes; order assumed |
| `set_unix_time` | `at_transmission: true`: put the current Unix time in when you transmit | Set Unix Time, 4 bytes |
| `set_adcs_opmode` | `mode`: 0 = Point, 1 = Detumble only | Set ADCS Opmode, 2 bytes |
| `set_power_mode` | `mode` (uint16) | Set power mode, 2 bytes |

`update_display` goes through image jobs, and `adcs_update_parameters` is
disabled until its 36-byte layout is known. The source of truth for names
and limits is `webapp/backend/commands_catalog.py`.

**Rules**

1. **Never start a job after its `deadline`.** Report `failed` instead. Once
   the deadline passes, the web app tells the team the job wasn't sent, so
   starting it late would make that untrue.
2. Check an image's `payload` against `size` and `sha256` before sending it.
3. Echo `job_id` and `attempt` exactly in every status. The web app ignores
   statuses for any other attempt.
4. Refuse a `version` you don't know, with a `failed` status.

### `gs:status`: what happened

`type: job.status`, no payload:

```json
{"version": 1, "job_id": "3f2c…", "attempt": 1, "state": "sending", "bytes_done": 4096, "at": "2026-11-20T18:02:11Z"}
```

| `state` | Meaning |
|---|---|
| `accepted` | You've picked the job up. Send it promptly, before the deadline. |
| `sending` | Progress; include `bytes_done`. |
| `delivered` | **Only when PVDX's CFDP receiver confirmed complete delivery** (a Finished PDU saying delivery complete, with a matching checksum). |
| `transmitted` | It went out over the radio with no acknowledgement path, so this isn't "delivered". Commands always end here, and so do images sent as an `Update display` command. |
| `failed` | It didn't go out, or wasn't confirmed. Put a short reason in `error`; the team sees it. |

If a job goes quiet, the web app flags it as stalled after 60 seconds without
a status, and fails it after 5 minutes so it can't block the queue. A later
status for the same attempt still corrects it, so report `delivered` if it
turns out the file arrived.

### `gs:downlink`: files from PVDX

`type: downlink.file`, with `payload`:

```json
{
  "version": 1,
  "downlink_id": "pic-2026-11-20-001",
  "kind": "picture",
  "format": "gray4",
  "width": 256,
  "height": 64,
  "size": 8192,
  "sha256": "…",
  "received_at": "2026-11-20T18:05:00Z"
}
```

`kind` is `picture`, `iv_curve` or `file`. `downlink_id` must be unique,
1–64 characters of letters, digits, `.`, `_` or `-`; repeats are ignored.
The web app shows previews for `gray4` and `gray8` pictures and stores
everything else for download. The camera's real format isn't known yet. The
maximum size is 4 MB.

### `gs:heartbeat`: is the ground station running

Every 5 seconds, `SET gs:heartbeat <json> EX 15` with:

```json
{"version": 1, "at": "2026-11-20T18:02:00Z", "station": "ground-station"}
```

The web app treats the ground station as offline, and sends nothing, when the
key is missing or `at` is more than 15 seconds old. Delete the key when you
shut down cleanly.

## Still to confirm with flight software

- Command ID numbers: probably the row numbers in the team's table, 1 to 13
- The uplink packet layout: probably `pvdx/src/uplink.rs` in gr-ccsds
- What the 1-byte data means for `Send IV Curve` (sent as 0) and `Turn on/off transmit` (1 on, 0 off)
- Device numbers and power mode values
- The 36-byte `ADCS Update Parameters` layout
- Pixel order within each byte
- Whether display images go up through CFDP or `Update display`
- The camera's picture format, and how PVDX names the files it sends down
