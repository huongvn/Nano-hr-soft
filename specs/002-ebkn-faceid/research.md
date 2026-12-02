# Research: EBKN FaceID Terminal Integration

**Sources**:

- the protocol document `../canopi-timekeeper-gw/DOC/FID/WebSocket SDK Protocol.docx`,
  extracted for reading;
- the production Node implementation `../canopi-timekeeper/server/`
  (`websocket-server.js` 703 lines, `xml-handler.js`, `device-sync.js`) and its test
  suite;
- this repo's `biometric/`, `attendance/`, `base/media_access.py`, `horilla/scheduling.py`
  and Compose files.

## R1. Where the terminal connection runs

The terminals are WebSocket **clients**. They connect to a URL set in the terminal menu,
retry every 10 s, and keep the socket open, sending `KeepAlive`. The app runs under
gunicorn (WSGI, `gthread` workers), which cannot hold WebSocket connections.

**Decision**: add a dedicated long-running process, `python manage.py
run_ebkn_gateway`.

- It runs as its own Compose service, `ebkn`, built from the same image as web and
  scheduler, with **exactly one replica**.
- It is an asyncio WebSocket server built on the `websockets` library. It talks to the
  database through the Django ORM (run in worker threads via `asgiref.sync_to_async`).
- Development: Compose publishes its port (8770) so LAN terminals can reach
  `ws://<host>:8770/`.
- Production: nginx proxies `wss://<host>/ebkn/` to it with the upgrade headers, and the
  service port is not published.

**Rationale**:

- Mirrors the reference architecture: one process owns all terminal sockets, the
  per-terminal request queue and the in-flight request. The protocol's responses
  carry only the request type, not a request id, so requests to one terminal must be
  strictly serialised (reference `sendRequest`).
- Leaves the web tier untouched.
- Follows the repo's own pattern for a singleton process (`run_scheduler`).

**Alternatives considered**:

- **Django Channels + an ASGI server for the whole app**: it would change how every
  request is served and add a channel layer just for this feature. Rejected as a
  large, risky platform change.
- **Channels only for one path**: it still needs a second server and a channel layer.
  It gives nothing over R1 for a single socket endpoint.
- **Keeping `canopi-timekeeper` as a bridge**: rejected by the owner (decision:
  integrate directly).

## R2. How the web tier gives the gateway work

Admins act in the web UI (approve, block, sync time, fetch logs, import users), and
employee edits must reach terminals. Web workers and the gateway are separate
processes.

**Decision**: the **database is the source of truth and the queue**.

- **Employee changes** become `EbknUserSync` rows: one per (terminal, employee), stored
  as "make this pair correct", as in the reference `markDirty`/`syncPair`.
- **One-off admin actions** become `EbknCommand` rows, with a type, arguments, status
  and result.
- **Wake-up**: the web side publishes a Redis message on `ebkn:wake` (Redis already runs
  in the stack: `REDIS_URL`) so the gateway reacts within a second. The gateway also
  polls every 5 s, so nothing is lost if Redis is down or the message is missed.
- **UI feedback**: the UI shows command results by polling the command row (HTMX), the
  same way the app already does progressive feedback.

**Rationale**:

- Survives restarts of either process.
- Gives the audit trail FR-024 needs for free.
- Matches the reference's "queue the pair, read the desired state at send time" design,
  which makes FR-016 hold: the end state matches the app, not each intermediate edit.

**Alternatives considered**:

- **Redis-only queue**: loses work on a Redis flush and adds a second source of truth.
- **The web process calling the gateway over HTTP**: a new internal API surface, and it
  fails while the gateway restarts.

## R3. Protocol subset used

Taken from the protocol document and the reference.

| Need | Message (direction) | Notes |
|---|---|---|
| Register | `Register` (T→S) → reply with `Token` | Reference: always issue a NEW token and leave the terminal pending; an approved serial that registers again goes back to pending (FR-004). |
| Authenticate | `Login` (T→S) with `Token` → `OK` / `FailUnknownToken` / `FailAccessDenied` | FR-002 |
| Liveness, clock | `KeepAlive` event (T→S) carries `DevTime`; reply with `ServerTime` | FR-012 (last seen, clock drift) |
| Recognition | `TimeLog_v2` event (T→S), fields `LogID`, `UserID`, `Time`, `AttendStat`, `VerifyMode`, `Action`, `TransID`, optional `Photo`/`LogImage` (base64 JPEG) | Acknowledge with `TransID` + `OK` **after** storing (FR-008); the terminal re-sends anything not acknowledged. |
| Admin log | `AdminLog_v2` event | Acknowledge, and store as an audit note only. |
| Re-fetch logs | `GetFirstGlog` / `GetNextGlog` (S→T) with a begin/end time | FR-011. This is a cursor, so it occupies the terminal's request slot until it is done. |
| Clock | `GetTime` / `SetTime` (S→T) | FR-013 |
| Users | `SetUserData` (`Type=Set` / `Delete`), `GetFirstUserData` / `GetNextUserData` | FR-014/015/018 |
| Face | `SetUserPhoto`, then `EnrollFaceByPhoto` (JPEG ≤ 32 KB) | FR-017. A face rejection is reported, not retried (reference). |

Out of scope: `SetAccessTimeZone`, `LockControl`, `RemoteEnroll`, network settings,
firmware upgrade and `EmptyAllData`.

**Message codec**:

- Parse XML with **`defusedxml`**, which blocks XXE and entity expansion because the
  input is untrusted.
- Build messages from an escaped template.
- Port the reference's field-name tolerance (`LogID|LogId|ID`, `UserID|UserCode|UID`,
  `Time|DateTime|Date`), which exists because firmware versions differ.

## R4. Turning a recognition into attendance

The existing module already turns punches into attendance with `clock_in` / `clock_out`
from `attendance.views.clock_in_out`, through the `Request` shim (see the Anviz and ZK
paths, and the four-way `device_direction` handling including `alternate`).

**Decision**: reuse that path as is. Per log:

1. Store the `EbknLog` first. A unique key gives idempotency (FR-009).
2. Acknowledge the terminal.
3. Resolve the employee through `BiometricEmployees(device, user_id)`.
4. Apply `device_direction`:
   - `in` → `clock_in`;
   - `out` → `clock_out`;
   - `alternate` → in if there is no open activity today, otherwise out (the Anviz
     logic);
   - `system` → the terminal's `AttendStat`. The protocol's values are "Duty On",
     "Overtime On", "Go Out Off" and "In" (in), and "Duty Off", "Overtime Off",
     "Go Out On" and "Out" (out). Anything else falls back to alternate.
   - Door and alarm `Action` values (`Tamper`, `HandLock`, `ProgLock`, `ProgOpen`,
     `ProgClose`, `AutoRecover`, `LockOver`, `IlgOpen`, `InvalidTZ`, `VerifyFail`)
     are not attendance:
     - with a user, they are stored and never applied;
     - with no user, they are acknowledged and not stored, so the terminal stops
       re-sending them.
5. Mark the log `applied=True`. When the employee is unknown, keep it as unmatched
   (FR-010).

**First in, last out** (added 2026-12-02, FR-007a):

- **How it works.** The day is recomputed from the logs rather than stepped
  punch by punch.
  - The working day of a recognition follows `clock_in`'s rule: for a night shift,
    a time before 12:00 belongs to the previous day. Its window is
    `[day 00:00, next day 00:00)`, or `[day 12:00, next day 12:00)` for a night
    shift.
  - in = the earliest attendance log of that employee in the window; out = the
    latest one.
  - The first log of a day goes through `clock_in`, so the attendance, the late-come
    check and the minimum hours are created as usual.
  - After that, the day's first activity gets in/out set directly. Worked hours,
    overtime, validation and early-out are recomputed with the module's own
    helpers (`activity_datetime`, `format_time`, `overtime_calculation`,
    `attendance_validate`, `early_out`).
- **Why not `clock_out`.** `clock_out` updates the employee's latest attendance,
  not the attendance of the recognition's day. A log that arrives late for an
  earlier day would land on the wrong record. Recomputing from the logs is
  order-independent and idempotent.
- **Logs only.** The span comes from the EBKN logs alone. The first version also
  counted the times already on the day's activity, so a wrong log corrected
  during the live test (the terminal had been an hour fast) could not shrink the
  span. A check-in made by another path that day is therefore replaced by the
  logs' span.
- **Scope.** The option is offered for EBKN only. The other brands' handlers do
  not know it, so the device form refuses it for them.

Unmatched logs are re-applied when an admin maps the user. The `applied` flag prevents
a second application.

**Duplicate key**: (terminal, `LogID`) when `LogID` is present. Otherwise (terminal,
`UserID`, `Time`), because some firmware omits `LogID` on re-sent logs. Both are backed
by database unique constraints. The second delivery acknowledges `OK` without
re-applying anything.

**Rationale**: one set of attendance rules for every brand (spec assumption). Night
shifts and late/early handling come for free.

## R5. Snapshots: storage, access, retention

**Decision**:

- **Storage**: snapshots go in an `ImageField` on `EbknLog`, uploaded to
  `biometric/ebknlog/snapshot/%Y/%m/`.
- **Access**: a dedicated rule in `base/media_access.py` for the snapshot prefix:
  the employee, their reporting manager, or holders of `attendance.view_attendance`.
  The generic rule would grant `view_ebknlog` holders, which is not the same as
  being allowed to see the employee's attendance (FR-021).
  The prefix is **not** added to `OPEN_MEDIA_PREFIXES`.
- **Retention**: an install-wide setting, `HORILLA_EBKN_SNAPSHOT_DAYS`
  (`env.int(..., default=90)`), documented in `.env.dist`. This is the same pattern as
  `HORILLA_SCHEDULER_HISTORY_DAYS`, as the owner asked (Q1). A daily job,
  `biometric.scheduler.trim_ebkn_snapshots`, registered with `register_job`, deletes
  the files and clears the field, and keeps the log (FR-022).

**Alternatives considered**: storing images in the database (bloats backups), and a
per-company setting (rejected by Q1).

## R6. Attendance face photo (Q2 = B)

**Decision**:

- A new model, `EmployeeFacePhoto` (one-to-one with `Employee`, in the `biometric`
  app), with an `ImageField` under `biometric/employeefacephoto/photo/`. It is kept
  apart from `Employee.employee_profile`.
- A custom permission, `biometric.manage_face_enrolment`, guards viewing and changing
  it.
- `media_access` resolves the path to the employee. View access requires that
  permission or being the employee themselves.
- Before sending, the photo is prepared with Pillow: EXIF orientation fixed, cropped
  to a centred portrait, resized to at most 480 px, JPEG quality stepped down until
  ≤ 32 KB. A photo that cannot be brought under the limit is reported (FR-017).

## R7. Security of the endpoint

- **Serials**: validated with the reference's `VALID_SERIAL` pattern before any
  storage or display.
- **Tokens**: a random 128-bit value sent to the terminal once at `Register`. The
  database stores **only a SHA-256 hash**, compared in constant time (the reference
  stores plain tokens — an improvement here).
- **Message size cap**: 2 MB per message, enough for a base64 snapshot. Larger frames
  close the socket.
- **Unknown serials**: they are refused and recorded in `EbknUnknownAttempt`, at most
  one row update per serial per minute.
- **TLS**: in production, `wss` is terminated at nginx.
- **Admin actions**: POST-only, permission-checked (`biometric.change_biometricdevices`
  and the module's existing permissions), and audited.

## R8. Testing approach

- **Codec unit tests**: parse/build round-trip, field-name variants, and refusal of a
  billion-laughs payload.
- **Handler tests**: drive the gateway's message handlers with a fake socket (no
  network), covering Register → pending, Login (unknown token, blocked, approved),
  KeepAlive, TimeLog_v2 (store → ack → attendance), duplicates, unmatched, snapshot.
- **Terminal simulator**: `biometric/ebkn/simulator.py`, a small scripted client used
  by an integration test against a real gateway on a random port. It also serves for
  manual QA without hardware.
- **Live terminal**: the quickstart walks through it with the real device (spec
  assumption: one terminal on the LAN).

## R9. Dependencies

| Package | Version | Licence | Why |
|---|---|---|---|
| `websockets` | 15.0.1 (exact pin) | BSD-3-Clause | asyncio WebSocket server |
| `defusedxml` | 0.7.1 (exact pin) | PSF | safe XML parsing of untrusted input |

`asgiref`, Pillow and redis-py are already installed.

## R10. Time zone and text encoding quirks

- **Time zone.** The terminals send and accept times as `YYYY-M-D-THH:mm:ssZ`, but the
  trailing `Z` does **not** mean UTC. It is the terminal's local wall-clock time. The
  reference builds it from local hours and works in production.
  - **Decision**: parse it as naive local time in the app's `TIME_ZONE`, then make it
    aware.
  - When sending, format server local time the same way.
  - Tests pin this with a fixed `TIME_ZONE`.
- **Name encoding.** The document says the `Name` field is base64 of UTF-16 LE, and
  the production reference (`xml-handler.js` `buildSetUserDataRequest` /
  `parseUserData`) does the same. (An earlier note here said the reference sends
  UTF-8; re-reading the code during implementation showed UTF-16 LE.)
  - **Decision**: send UTF-16 LE; read UTF-16 LE and strip NUL padding.
  - Quickstart step Q4 verifies a Vietnamese name with diacritics on the live
    terminal before release. The encoding is one function if a firmware differs.
- **Log re-fetch paging.** The reference sends `GetFirstGlog` with `BeginLogPos=0`
  and `StartTime`, then `GetNextGlog` with `BeginLogPos = previous LogID + 1` until
  `Result != OK`. There is no end time on the wire: the gateway stops at the end of
  the range itself.
- **SetUserData.** `Type=Set` must carry `AllowNoCertificate=Yes`, or the terminal
  refuses a user who has no card, password or face yet (every photo-only user).
- **Pending terminals.** Login with a valid token from a pending terminal binds the
  socket and answers `FailAccessDenied`; when the admin approves, the live socket is
  trusted at once (reference `/device/authorize`). Events other than KeepAlive from an
  untrusted socket are not stored and not acknowledged, so the terminal keeps them.
- **Serial pattern.** The reference allows dots and up to 64 characters
  (`^[A-Za-z0-9._-]{1,64}$`); this feature uses the same pattern.
- **User IDs.** The terminal accepts numeric `UserID` 1–99999999 only. The mapping
  therefore stores a numeric terminal user ID.
  - The default proposal is the employee's numeric badge ID, if it fits.
  - Otherwise the next free number on that terminal.
