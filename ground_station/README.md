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
a 50,000 bits per second link (`--bitrate`). "Send pictures" and "Send IV
Curve" make it send back test files.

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
each pair is in the high 4 bits (not confirmed yet).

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
the binary uplink format, including the command ID numbers. `#` is the row
number in the team's table (2026-12-04), which is probably the command ID.

| # | `command` | `args` | Team table |
|---|---|---|---|
| 0 | `set_device_enabled` | `device` (uint16), `enabled` (bool) | Set device as enabled/disabled, 3 bytes |
| 1 | none: sent as an `uplink.display_image` job, see above | | Update display, 8192 bytes |
| 2 | `set_iv_curve_resolution` | `sampling_resolution` (uint32) | Set IV Curve Resolution, 4 bytes |
| 3 | `send_iv_curve` | none | Send IV Curve, 1 byte |
| 4 | `set_transmit` | `on` (bool) | Turn on/off transmit, 1 byte |
| 5 | `reboot` | `flag` (always 1) | Reboot, 1 byte |
| 6 | `take_picture` | `timestamp` (Unix seconds) | Take picture, 4 bytes |
| 7 | `send_pictures` | `count` (int32, at least 1) | Send pictures, 4 bytes |
| 8 | `set_kepler_coefficients` | `inclination`, `raan`, `eccentricity`, `argument_of_perigee`, `mean_anomaly`, `mean_motion` (floats) | Set Kepler coefficients, 24 bytes; order assumed |
| 9 | `set_unix_time` | `at_transmission: true`: put the current Unix time in when you transmit | Set Unix Time, 4 bytes |
| 10 | `set_adcs_opmode` | `mode`: 0 = Point, 1 = Detumble only | Set ADCS Opmode, 2 bytes |
| 11 | `adcs_update_parameters` | `epoch` (Julian date), the 6 orbit elements above, `b_star` (floats); `rotation_0`, `rotation_1`, `rotation_2` (int8); `flip_x`, `flip_y`, `flip_z`, `bdot_only`, `magnetorquers_off` (bool) | ADCS Update Parameters, 40 bytes |
| 12 | `set_power_mode` | `mode`: 2 = auto, 1 = low, 3 = high | Set power mode, 2 bytes |

`set_power_mode` values are the table's 2-bit codes read as binary (auto = 10,
low = 01, high = 11). 00 means "no change", so the web app never sends it.

Best guesses for the binary format, none confirmed by flight software:

- Multi-byte numbers are big-endian, as in `gr-ccsds/pvdx/src/uplink.rs`.
- `set_device_enabled`: uint16 device, then one byte, 1 = enabled, 0 = disabled.
- `set_transmit`: 1 = on, 0 = off (a set, not a toggle).
- `send_iv_curve`: the byte is 0.
- `reboot`: the byte is 1.
- `set_adcs_opmode` and `set_power_mode`: the value as a uint16, so high power
  is `00 03`.
- Kepler floats go in the order listed above, as float32.
- `adcs_update_parameters`, from the team's ADCS table: bytes 0-7 `epoch` as
  float64; 8-35 the 6 orbit elements then `b_star`, float32 each; 36-38 the
  3 rotation values as int8; byte 39 packs the flags with bit 0 as the least
  significant: bits 0-2 `flip_x`, `flip_y`, `flip_z`, bit 3 `bdot_only`,
  bit 4 `magnetorquers_off`, bits 5-7 zero. The table lists the flags as
  u3 + u1 + u1, so the byte they share and their bit order are guesses.

The source of truth for names and limits is
`webapp/backend/commands_catalog.py`.

Rules:

1. Don't start a job after its `deadline`; report `failed` instead. The web
   app tells the team a job wasn't sent once its deadline passes.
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
| `accepted` | You've picked the job up |
| `sending` | Progress; include `bytes_done` |
| `delivered` | PVDX's CFDP receiver confirmed the whole file arrived |
| `transmitted` | Sent with no confirmation. Commands always end here, and so do images sent as `Update display` |
| `failed` | Not sent or not confirmed; put a short reason in `error` |

A job with no status for 60 seconds is marked stalled, and failed after 5
minutes. A later status for the same attempt still updates it.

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
- What the 1-byte data means for `Send IV Curve` and `Turn on/off transmit`
- Device numbers and power mode values
- The 36-byte `ADCS Update Parameters` layout
- Pixel order within each byte
- Whether display images go up through CFDP or `Update display`
- The camera's picture format, and how PVDX names the files it sends down
