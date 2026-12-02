---
description: "Task list for the EBKN FaceID terminal integration"
---

# Tasks: EBKN FaceID Terminal Integration

**Input**: `specs/002-ebkn-faceid/`, which holds `plan.md`, `spec.md`, `research.md`
(R1–R10), `data-model.md`, `contracts/`, and `quickstart.md`.

**Tests**: required by constitution Principle II. Write each story's tests first and
watch them fail before implementing.

**Order of stories**:

- US1 and US2 are both P1. **US2 (terminal management) comes first** because the
  independent test of US1 needs an approved terminal.
- The shared session layer (Register/Login/KeepAlive) lives in Foundational.
- MVP = US2 + US1.

**Conventions**:

- Run tests with
  `docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 python manage.py test biometric … --noinput`.
- Protocol behaviour follows `contracts/terminal-protocol.md`; the reference is
  `../canopi-timekeeper/server/websocket-server.js` and `device-sync.js`.
- Never import attendance at module level: use `apps.is_installed("attendance")`
  (Principle I).

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

- [X] T001 Add `websockets==15.0.1` and `defusedxml==0.7.1` (exact pins, licences BSD-3 and PSF, research R9) to `requirements.txt`. Rebuild the web image (`docker compose build web`) and confirm `python -c "import websockets, defusedxml"` works in the container.
- [X] T002 [P] Add settings in `horilla/settings/base.py`, next to `HORILLA_SCHEDULER_HISTORY_DAYS` (line ~506), and document each in `.env.dist`:
  - `HORILLA_EBKN_SNAPSHOT_DAYS = env.int(..., default=90)`;
  - `HORILLA_EBKN_PORT` (8770);
  - `HORILLA_EBKN_MAX_MESSAGE_BYTES` (2097152);
  - `HORILLA_EBKN_REQUEST_TIMEOUT` (10).
- [X] T003 [P] Create the package `biometric/ebkn/__init__.py`. Its docstring points to `specs/002-ebkn-faceid/contracts/terminal-protocol.md`.

---

## Phase 2: Foundational (blocking)

**Purpose**: data model, codec and the gateway skeleton with the trust/session rules
that every story needs.

### Tests first

- [X] T004 [P] Write `biometric/tests/test_ebkn_codec.py`. It covers:
  - parse/build round-trip for `Register`, `Login`, `KeepAlive`, `TimeLog_v2`,
    `SetUserData`, `GetFirstGlog`;
  - field-name variants (`LogID|LogId|ID`, `UserID|UserCode|UID`, `Time|DateTime|Date`,
    `TransID|TransId|TID`);
  - the time format `YYYY-M-D-THH:mm:ssZ` parsed as **local** `TIME_ZONE`, not UTC
    (R10), and formatted back the same way;
  - `Name` base64 of UTF-16 LE both ways, NUL padding stripped (R10);
  - a payload with `<!DOCTYPE`/`<!ENTITY` refused (billion laughs, XXE) and an
    oversized frame refused.
- [X] T005 [P] Write `biometric/tests/test_ebkn_session.py` against the pure session
  layer (no network). It covers:
  - Register: unknown serial → `Fail`, plus one `EbknUnknownAttempt` (updated at most
    once a minute); blocked → `Fail`; known serial → new token, only its SHA-256
    stored, state `pending`; approved serial registering again → `pending` with
    `state_reason` set (FR-004);
  - Login: `OK` only for `approved` with a matching hash compared in constant time;
    otherwise `FailUnknownToken` or `FailAccessDenied`;
  - invalid serials (not `^[A-Za-z0-9._-]{1,64}$`) refused before any DB write;
  - KeepAlive updates `last_seen`, `device_clock` and `clock_checked_at`, and replies
    with `ServerTime`;
  - any event before Login is ignored.

### Implementation

- [X] T006 Extend `biometric/models.py` and create migration
  `biometric/migrations/0003_ebkn_terminals.py`, following `data-model.md` exactly:
  - `BIO_DEVICE_TYPE` += `("ebkn", _("EBKN FaceID"))`;
  - `BiometricEmployees`: conditional `UniqueConstraint(device_id, user_id)`. The
    migration first checks for existing duplicates and raises a clear error listing
    them rather than deleting anything (constitution IV);
  - new `EbknTerminal`:
    - `serial_no` Char(64), unique; `state` choices pending/approved/blocked, default
      `pending`; `state_reason` Char(255), blank; `token_hash` Char(64), blank;
    - `connected`; `last_seen`; `last_ip` GenericIPAddress; `device_clock`;
      `clock_checked_at`; `firmware` Char(64);
  - new `EbknLog`:
    - unique `(terminal, log_id)` when `log_id != ""`, and unique
      `(terminal, user_id, punched_at)`;
    - `snapshot` ImageField with `upload_to="biometric/ebknlog/snapshot/%Y/%m/"`;
    - `employee_id` FK with `SET_NULL`; `applied`; `apply_error`; `source`
      live/refetch;
    - indexes `(employee_id, punched_at)` and `(applied, employee_id)`;
  - new `EbknUserSync`: unique `(terminal, employee)`, with `with_photo`, `version`,
    `attempts`, `last_error`;
  - new `EbknUserState`: one-to-one with `BiometricEmployees`; `result`
    synced/failed/deleted; `face` none/accepted/rejected; `face_reason`;
    `photo_digest`;
  - new `EbknCommand`: `kind` sync_time/fetch_logs/import_users/approve/block/unblock
    (the last three are audit-only rows, A1); `status`
    queued/running/done/failed; JSON `args`/`result`; `requested_by`;
  - new `EbknUnknownAttempt`;
  - new `EmployeeFacePhoto`: one-to-one with `Employee`, `upload_to="biometric/employeefacephoto/photo/"`,
    `Meta.permissions = [("manage_face_enrolment", "Can manage attendance face photos")]`.
- [X] T007 [P] Implement `biometric/ebkn/codec.py`:
  - `parse(frame: bytes|str) -> (kind, name, fields)` using `defusedxml.ElementTree`;
  - `build_response(name, **fields)` and `build_request(name, **fields)` with escaped
    values;
  - `parse_device_time` / `format_device_time` (local `TIME_ZONE`, R10);
  - `encode_name` / `decode_name`;
  - the field-name aliases.

  Make T004 pass.
- [X] T008 Implement `biometric/ebkn/session.py`: pure functions over the ORM for
  Register/Login/KeepAlive and the unknown-attempt throttle. Tokens use
  `secrets.token_hex(16)` (or uuid4) and are stored as `hashlib.sha256(...).hexdigest()`;
  compare with `hmac.compare_digest`. Make T005 pass. (depends on T006, T007)
- [X] T009 Implement `biometric/ebkn/gateway.py`, the asyncio server built on
  `websockets.serve`, with `max_size=HORILLA_EBKN_MAX_MESSAGE_BYTES`:
  - a connection table keyed by serial: the newest **proven** socket wins, and the
    previous socket's in-flight request fails;
  - per-terminal `asyncio.Lock` + `request(name, xml, timeout)`, so only one request is
    in flight and the response is matched by `<Response>` name (FR-023);
  - session messages dispatched to `session.py` through `asgiref.sync_to_async`;
  - `connected=False` on close;
  - liveness (C1, FR-012/SC-007): `ping_interval=30`, `ping_timeout=30`, plus a sweep
    every 30 s that marks `connected=False` for any terminal with no message for
    more than 90 s (`session.mark_stale`), so a terminal that loses power shows
    offline within 2 min. Test `mark_stale` in `test_ebkn_session.py`;
  - a heartbeat row every 30 s;
  - a wake-up listener on Redis `ebkn:wake` when `REDIS_URL` is set, plus a 5 s poll
    loop that calls the story hooks (registered later by US1–US3).

  (depends on T008)
- [X] T010 Create `biometric/management/commands/run_ebkn_gateway.py` with `--port`
  (default `HORILLA_EBKN_PORT`) and `--check` (exit 0 if the heartbeat is < 90 s old).
  It exits 0 with a log line when `biometric` is not installed. Add the `ebkn` service
  to `docker-compose.yml`:
  - same build, env and media volume as `scheduler`, plus `HORILLA_SKIP_RELEASE_TASKS=1`;
  - `command: python manage.py run_ebkn_gateway`;
  - `ports: ["8770:8770"]`;
  - healthcheck `run_ebkn_gateway --check`;
  - a comment that the service must stay at one replica.

  (depends on T009)

**Checkpoint**: T004–T005 pass, `docker compose up -d ebkn` is healthy, and
`biometric/ebkn/simulator.py` is not written yet.

---

## Phase 3: User Story 2 — Register and manage terminals (P1)

**Goal**: add, approve, block and unblock terminals; see status, clock and queue; sync
time; fetch logs; list unknown terminals (FR-001…FR-005, FR-011…FR-013, FR-024).

**Independent Test** (spec US2):

1. Add a serial, point the terminal (or the simulator) at the gateway → pending, and no
   logs are accepted.
2. Approve → online within 10 s.
3. Power off → offline within 2 min, with last-seen shown.

### Tests first

- [X] T011 [P] [US2] Write `biometric/tests/test_ebkn_admin.py` with the test client:
  - adding an EBKN device requires a valid serial and hides IP/port/password;
  - approve, block and unblock are POST-only, require `biometric.change_biometricdevices`,
    and write audit history;
  - block sets the state and wakes the gateway;
  - the unknown-terminals panel lists `EbknUnknownAttempt`, and **Add** prefills the
    serial;
  - the device card shows status text (online/offline/pending/blocked), last seen,
    clock drift (flagged at > 5 min) and the queued-change count;
  - sync time / fetch logs create an `EbknCommand` and the UI polls its result.
- [X] T012 [P] [US2] Write `biometric/tests/test_ebkn_commands.py`, driving the command
  runner with a fake terminal transport:
  - `sync_time` sends `SetTime` with server local time and refreshes the clock;
  - `fetch_logs` iterates `GetFirstGlog(StartTime)`/`GetNextGlog(LogID+1)`, stops past the range end, and reports
    `{"new": n, "known": k}` without duplicating rows;
  - a terminal timeout marks the command `failed` without affecting other terminals.

### Implementation

- [X] T013 [US2] Extend `biometric/forms.py`, `biometric/views.py`,
  `biometric/cbv/biometric.py` and `biometric/templates/biometric/biometric_device_form.html`:
  - EBKN type fields: serial no. validated with `^[A-Za-z0-9._-]{1,64}$`, name, company,
    direction;
  - create or update the `EbknTerminal` with the device;
  - EBKN-specific card content (status, last seen, drift, queue) in the device list
    partial.
- [X] T014 [US2] Add the POST actions approve/block/unblock/sync-time/fetch-logs to
  `biometric/views.py` and `biometric/urls.py`:
  - `@permission_required("biometric.change_biometricdevices")`;
  - audit (A1, FR-024): every action writes an `EbknCommand` row with
    `requested_by`. Approve/block/unblock are kinds that finish immediately
    (`status=done`); sync time / fetch logs / import users run in the gateway. The
    "add" action is covered by `BiometricDevices.created_by`. The terminal page lists
    the last actions;
  - each action publishes `ebkn:wake`;
  - fetch-logs takes a date range form.

  New template partial: `biometric/templates/biometric/ebkn/terminal_actions.html`,
  which includes a "copy connection URL" helper.
- [X] T015 [P] [US2] Add the unknown-terminals panel: a view plus
  `biometric/templates/biometric/ebkn/unknown_terminals.html`, linked from
  `nav_biometric_devices.html`, with an **Add** button prefilled with the serial.
- [X] T016 [US2] Implement `biometric/ebkn/commands.py`, with runners for `sync_time`
  and `fetch_logs`. Log rows go through `logs.store_log(..., source="refetch")` (stub
  until T021, then real). Register its hook in the gateway poll loop and make T012
  pass. Block closes the socket immediately (gateway state watcher).
- [X] T017 [US2] Make `poll_biometric_devices` in `biometric/views.py` skip
  `machine_type == "ebkn"` explicitly, and add a regression assertion to
  `biometric/tests/test_ebkn_admin.py`.

**Checkpoint**: T011–T012 pass. The quickstart §3 steps Q1–Q3 work with a real
terminal or with the simulator (written in T036).

---

## Phase 4: User Story 1 — Recognitions become attendance (P1) 🎯 MVP with US2

**Goal**: store, acknowledge and apply each recognition idempotently, with direction
modes and unmatched handling (FR-006…FR-010).

**Independent Test** (spec US1):

1. Map one employee and recognise them → check-in within 10 s.
2. Recognise while offline, then reconnect → the log is recorded once.

### Tests first

- [X] T018 [P] [US1] Write `biometric/tests/test_ebkn_logs.py`:
  - `TimeLog_v2` for a mapped user: the `EbknLog` is stored **before** the ack, and the
    ack carries `TransID` + `OK`;
  - attendance is created through `clock_in`;
  - direction modes:
    - `in` → in, `out` → out;
    - `alternate` → in when there is no open activity today, otherwise out;
    - `system` maps `AttendStat`: "Duty On"/"Overtime On"/"Break In" → in;
      "Duty Off"/"Overtime Off"/"Break Out" → out; anything else → alternate;
  - 100 repeats of the same log (same `LogID`, and separately with no `LogID` but the
    same user/time) → 1 row and 1 attendance effect, and the ack is still `OK` (SC-003);
  - unmapped user → stored with `employee_id NULL`, no attendance;
  - storage failure → ack `Fail`;
  - offline backlog delivered in time order → all stored once.
- [X] T019 [P] [US1] Write `biometric/tests/test_ebkn_unmatched.py`: mapping a user to an
  employee applies that user's unapplied logs exactly once (FR-010). With attendance
  not installed (patch `apps.is_installed`), logs are stored and nothing errors.

### Implementation

- [X] T020 [US1] Implement `biometric/ebkn/logs.py`:
  - `store_log(terminal, fields, source)` → `(log, created)`, catching `IntegrityError`
    on the two unique constraints as "already known";
  - `apply_log(log)`, which resolves `BiometricEmployees(device, user_id)` and calls
    `attendance.views.clock_in_out.clock_in/clock_out` through
    `attendance.methods.utils.Request`. The direction logic mirrors the Anviz path in
    `biometric/views.py` (R4). It sets `applied`/`apply_error` and is guarded by
    `apps.is_installed("attendance")`.
- [X] T021 [US1] Wire `TimeLog_v2`/`TimeLog`/`AdminLog_v2` in `biometric/ebkn/gateway.py`:
  - store via `sync_to_async`, then ack with `OK`, or `Fail` if storing raised;
  - apply after the ack, so a slow attendance write never delays the ack;
  - `AdminLog_v2` → ack only.

  Make T018 pass.
- [X] T022 [US1] Add the unmatched-logs list and a "map to employee" action:
  - view, `biometric/urls.py` route, and
    `biometric/templates/biometric/ebkn/unmatched_logs.html`;
  - mapping creates or updates the `BiometricEmployees` row and re-applies that user's
    unapplied logs (`logs.reapply_for(terminal, user_id)`).

  Make T019 pass.

**Checkpoint (MVP)**: US2 + US1 tests pass. Quickstart Q1–Q3 + Q5 (no snapshot yet),
Q6 (logs part) and Q7 work.

---

## Phase 5: User Story 3 — Push employees and faces (P2)

**Goal**: an attendance face photo (Q2 = B), assignment in bulk, the sync queue with
offline catch-up, face preparation and rejection handling, and import of terminal users
(FR-014…FR-019).

**Independent Test** (spec US3):

1. Three employees with face photos → recognisable without enrolling at the device.
2. Deactivate one → removed within 1 min.
3. Do the same while the terminal is offline → applied after reconnect.

### Tests first

- [X] T023 [P] [US3] Write `biometric/tests/test_ebkn_sync.py`:
  - the desired state is read at send time:
    - active and mapped → `SetUserData Set` with a numeric `UserID`, UTF-16 LE base64
      `Name`, `Enabled=Yes`, `AllowNoCertificate=Yes`;
    - unmapped, deactivated or deleted → `Delete`;
  - three edits while offline → one row, version bumped, and one end-state push on
    reconnect (FR-016);
  - a transport error keeps the row queued and increments `attempts`;
  - any reply to `Delete` ends the attempt;
  - a face rejection is recorded in `EbknUserState.face=rejected` with `face_reason`
    and is not retried until `photo_digest` changes (FR-017);
  - the queue for a terminal drains on Login.
- [X] T024 [P] [US3] Write `biometric/tests/test_ebkn_faces.py`. `faces.prepare(image)`:
  - output is JPEG ≤ 32768 bytes for large PNG/JPEG inputs;
  - EXIF orientation is applied;
  - a too-small or corrupt image raises a clear error;
  - the profile photo (`Employee.employee_profile`) is **never** used.
- [X] T025 [P] [US3] Write `biometric/tests/test_ebkn_face_photo_access.py`:
  - the face photo form and view require `biometric.manage_face_enrolment`;
  - `/media/biometric/employeefacephoto/...` is served to the employee themselves and
    to permission holders, and refused to a colleague and to the reporting manager
    without the permission;
  - saving a new photo queues `EbknUserSync(with_photo=True)` for each EBKN terminal the
    employee is mapped to.

### Implementation

- [X] T026 [P] [US3] Implement `biometric/ebkn/faces.py` with Pillow: apply EXIF
  orientation, centre-crop to portrait, resize to ≤ 480 px, and step JPEG quality down
  until ≤ 32 KB (R6). Make T024 pass.
- [X] T027 [US3] Implement `biometric/ebkn/sync.py`:
  - `mark_dirty(employee, terminals, with_photo)` upserts `EbknUserSync`, bumps
    `version` and publishes `ebkn:wake`;
  - `sync_pair(terminal, employee)` follows the reference `device-sync.js` logic:
    `SetUserData`, then `SetUserPhoto` + `EnrollFaceByPhoto` when `with_photo` and the
    digest changed;
  - `drain(terminal)`;
  - `EbknUserState` is updated after each push.

  Hook `drain` into gateway Login and into the poll loop. Make T023 pass.
- [X] T028 [US3] Create `biometric/signals.py`, connected in `biometric/apps.py`
  `ready()`. Saving or deleting `Employee` (name, `is_active`), `BiometricEmployees`
  (create/delete) or `EmployeeFacePhoto` → `sync.mark_dirty` for the affected EBKN
  terminals only.
- [X] T029 [US3] Add the "Attendance face photo" section to the employee profile:
  - form and view in `biometric/forms.py` and `biometric/views.py`;
  - template `biometric/templates/biometric/ebkn/face_photo.html`, included from the
    profile tab `horilla_theme/templates/tabs/personal_tab.html` behind
    `{% if "biometric"|app_installed and perms.biometric.manage_face_enrolment %}`;
  - upload, replace and remove; show the last per-terminal face result.
- [X] T030 [US3] Add a media access rule for (implemented as a path-rule registry in `base/media_access.py`, `register_path_rule`, with the rule in `biometric/media_rules.py`, so `base` does not import `biometric`)
  `biometric/employeefacephoto/`: allow the employee themselves or holders of
  `biometric.manage_face_enrolment`; everyone else is refused. Do **not** add the
  prefix to `OPEN_MEDIA_PREFIXES`. Make T025 pass.
- [X] T031 [US3] Extend the "employees in device" screen
  (`biometric/templates/biometric/list_employees_biometric.html` and its view):
  - per-row sync state, face state and reason;
  - a **Re-send** action;
  - bulk assign by company or department, which proposes a numeric terminal user ID
    (the badge ID if it is numeric and ≤ 99999999, otherwise the next free number, R10).
- [X] T032 [US3] Implement the `import_users` command in `biometric/ebkn/commands.py`
  (`GetFirstUserData`/`GetNextUserData`) and a confirmation screen,
  `biometric/templates/biometric/ebkn/import_users.html`. Suggested matches use the
  numeric user ID, then the badge ID. Nothing is linked until it is confirmed
  (FR-018). Add tests to `biometric/tests/test_ebkn_commands.py`.

**Checkpoint**: T023–T025 pass; quickstart Q4 and Q6 (push part) work.

---

## Phase 6: User Story 4 — Recognition snapshots (P3)

**Goal**: store the snapshot, show it, protect it, and expire it
(FR-020…FR-022, Q1).

**Independent Test**: recognise on a terminal with the photo option on, and open the
attendance entry → the snapshot is shown, and a colleague cannot open it.

### Tests first

- [X] T033 [P] [US4] Write `biometric/tests/test_ebkn_snapshots.py`:
  - `LogImage` base64 is decoded and saved under `biometric/ebknlog/snapshot/%Y/%m/`;
  - a corrupt or non-JPEG image stores the log without a snapshot and logs a warning;
  - `/media/` access (U1, FR-021): the employee, their reporting manager and holders
    of `attendance.view_attendance` are allowed; a colleague is refused, and so is a
    user holding only `biometric.view_ebknlog`;
  - the retention job deletes the file and clears the field for logs older than
    `HORILLA_EBKN_SNAPSHOT_DAYS`, and keeps the log and the attendance (FR-022,
    SC-008).

### Implementation

- [X] T034 [US4] In `biometric/ebkn/logs.py` `store_log`, decode `LogImage` when
  `Photo=Yes`, verify it with Pillow, and save it to `EbknLog.snapshot`. Show a
  thumbnail on the attendance activity detail (implemented in `biometric/attendance_ext.py`
  through the `_inherit` model and view extension points, loaded only when attendance
  is installed, so attendance templates are untouched).
  Look the log up by employee and the matching in/out datetime (± 1 min).
  Add a dedicated rule in `base/media_access.py` for `biometric/ebknlog/snapshot/`
  (U1): allow the employee, their reporting manager, and holders of
  `attendance.view_attendance`; refuse everyone else, even with `view_ebknlog`.
- [X] T035 [US4] Create `biometric/scheduler.py` with `trim_ebkn_snapshots()`,
  registered with `register_job(trim_ebkn_snapshots, "cron", job_id="biometric.trim_ebkn_snapshots", hour=2, minute=30)`.
  It deletes files older than `HORILLA_EBKN_SNAPSHOT_DAYS` days in batches of 500.
  Confirm that `run_scheduler --list` shows it. Make T033 pass.

**Checkpoint**: T033 passes; quickstart Q5 shows the snapshot.

---

## Phase 7: Polish & cross-cutting

- [X] T036 [P] Implement `biometric/ebkn/simulator.py`, a scripted terminal:
  - arguments `--url --serial --token-file --punch USERID [--offline-burst N] [--photo FILE]`;
  - it speaks Register/Login/KeepAlive/TimeLog_v2;
  - it answers `SetUserData`/`SetTime`/`GetFirstGlog` minimally.

  Then write `biometric/tests/test_ebkn_integration.py` (`TransactionTestCase`): start
  the real gateway on a random port in a thread and drive it with the simulator. Cover
  register → pending → approve → login → punch → attendance, the offline burst stored
  once, and block → disconnected. This checks SC-001/SC-002 locally. Also (C2,
  SC-006): with the terminal offline, edit one employee three times, reconnect, and
  assert the terminal ends in the app's state within the test's 5-minute budget
  (in practice seconds).
- [X] T037 [P] Production wiring:
  - `docker-compose.prod.yml`: `ebkn` with `ports: !override []` and the prod env
    block, like scheduler;
  - `docker/nginx.conf`: `location /ebkn/` with the upgrade headers,
    `proxy_read_timeout 120s` and `client_max_body_size 2m`
    (`contracts/gateway-ops.md`);
  - extend the existing Compose wiring test (`base/tests/test_scheduling.py`
    `DeploymentWiringTests`) to assert one `ebkn` replica, no published port in prod,
    and the nginx location.
- [X] T038 [P] Load sanity: a test or management script that connects 20 simulated
  terminals and sends 1 punch/s each for 60 s. Assert that p99 from receipt to
  attendance is ≤ 10 s (SC-001, SC-009). Record the result in
  `specs/002-ebkn-faceid/live-check.md`. Ask the owner before running it on the
  laptop, per the CLAUDE.md heavy-load rule.
- [X] T039 Add a CHANGELOG `## [Unreleased]` → `### Added` entry: EBKN FaceID terminals,
  the new `ebkn` service, the nginx location for production, the `HORILLA_EBKN_*`
  settings, the face photo permission, and the upgrade steps (migrate, add the service,
  reload nginx).
- [X] T040 Run the gates on the changed files:
  - `uvx ruff@0.16.5 check .`;
  - Black 24.4.2 and isort 5.13.2.

  Run the full `biometric attendance employee base` suites with all modules installed,
  plus a startup check with `HORILLA_DISABLED_APPS` set.
- [X] T041 Run quickstart §1–§4, including the live-terminal steps Q1–Q8 with the
  owner's EBKN terminal. Verify the Vietnamese name rendering (R10) and record it in
  `specs/002-ebkn-faceid/live-check.md`. Also record SC-005 (C3): time HR spends
  putting 50 employees with face photos onto the terminal (target < 5 min) and the
  face acceptance rate (target ≥ 95%). Commit on `002-ebkn-faceid` as
  `[ADD] BIOMETRIC: Integrate EBKN FaceID terminals`. Push and open the PR to
  `develops` only when the owner asks.

---

## Phase 8: First in, last out (FR-007a, added 2026-12-02 after the live test)

- [X] T042 [US1] Write `biometric/tests/test_ebkn_first_last.py`:
  - punches at 08:00, 12:00, 13:00 and 17:30 → one activity 08:00–17:30, and the
    attendance shows in 08:00, out 17:30, worked 09:30;
  - a single punch → checked in, no check-out;
  - arrival order 17:30, then 08:00, then 12:00 gives the same result;
  - a night shift: 22:00 and next-day 06:00 → one working day;
  - a late log for an earlier day changes that day, not the latest one;
  - the device form refuses `first_last` for non-EBKN types.
- [X] T043 [US1] Add `first_last` to `BiometricDevices.BIO_DEVICE_DIRECTION`, with
  migration `biometric/migrations/0005_first_last_direction.py`, and refuse it for
  non-EBKN types in `BiometricDeviceForm.clean`.
- [X] T044 [US1] Implement it in `biometric/ebkn/logs.py` `apply_log`:
  `_day_window`, `_apply_first_last` (recompute from the logs; `clock_in` for a new
  day, then set in/out on the day's first activity and recompute with the attendance
  helpers). Make T042 pass.
- [X] T045 Re-run the live terminal check (Q5 again) with the terminal on
  `first_last`, and record the result in `live-check.md`.

## Phase 9: Terminal time zone (FR-013a, added 2026-12-02 after the live test)

The protocol has no time-zone field in `SetDeviceInfo`. The only related setting is
`GetDeviceInfoExt` / `SetDeviceInfoExt` with `ParamName=NTPServer` and values
`Value1…Value5`, whose meaning the document does not give. So it is read before
anything is written.

- [X] T046 [US2] Add a `read_setting` command (`GetDeviceInfoExt`, args `{"param": ...}`,
  result `{"Value1".."Value5"}`) with a test in `test_ebkn_commands.py`. Read
  `NTPServer` from the live terminal E2025040033 and record the values in
  `live-check.md`.
- [X] T047 [US2] Layout found by T046: Value1 = server, Value2 = UTC offset in minutes,
  Value3 = interval. Add a
  `set_time_zone` command (`SetDeviceInfoExt NTPServer`) that keeps the other values
  and sets the zone to the install's `TIME_ZONE` offset. Add tests.
- [X] T048 [US2] Add a "Time zone" action on the EBKN card: show the current
  setting, with a confirm button to set it to the install's zone, POST-only and
  audited (FR-024).
- [X] T049 Live check: set the zone on E2025040033, Sync time, and confirm that the
  drift stays under 5 s for at least an hour.

## Phase 10: Re-evaluate late arrival (FR-007b, added 2026-12-02)

- [X] T050 [US1] In `_apply_first_last`:
  - for the current day, sync the attendance's shift with the employee's current
    shift; an earlier day keeps its shift, or takes the employee's shift if it had
    none;
  - set `attendance_day` and `minimum_hour` from the schedule;
  - always replace the late-come record via `late_come()`.

  Tests in `test_ebkn_first_last.py`, one per example:
  - a shift is assigned after the first scan → late arrival recorded at the next
    scan;
  - a wrong shift is corrected the same day → the late record is removed;
  - the grace time is widened → the late record is removed.

- [X] T051 [US1] FR-007c: add `recompute_range`, a "Recalculate" card action
  (first-in/last-out terminals only; needs `attendance.change_attendance`), a
  date-range form with "use each employee's current shift" (at most 62 days), an
  audit row of kind `recalculate` (migration 0007), and tests. It runs in the
  scheduler process (`biometric.run_ebkn_recalculations`, every 30 s), one short
  transaction per day, with progress shown in the popup, so it never holds a web
  worker or the gateway's database thread.

## Dependencies & Execution Order

- **Setup (T001–T003)**: no dependencies.
- **Foundational (T004–T010)**: after Setup. **Blocks every story**. Order: T006 →
  T007 → T008 → T009 → T010; T004/T005 are written first.
- **US2 (T011–T017)**: after Foundational. T016 uses a stub `store_log` until T020.
- **US1 (T018–T022)**: after Foundational; needs US2 to approve terminals in its
  independent test. T020 → T021 → T022.
- **US3 (T023–T032)**: after Foundational (models, gateway). Independent of US1/US2
  logic. T026 → T027 → T028; T029–T031 after T006; T032 after T016.
- **US4 (T033–T035)**: after US1 (T020/T021 store path).
- **Polish (T036–T041)**: T036 after US1; T037 any time after T010; T038 after T036;
  T039–T041 last.

### Parallel opportunities

- Setup: T002 ∥ T003.
- Foundational tests: T004 ∥ T005; T007 ∥ T006.
- US2: T011 ∥ T012; T015 ∥ T013/T014.
- US1: T018 ∥ T019.
- US3 tests: T023 ∥ T024 ∥ T025; T026 ∥ T029 ∥ T030.
- Polish: T036 ∥ T037; T039 ∥ T040 prep.

### Parallel example: User Story 3

```text
Batch A (tests):        T023, T024, T025
Batch B (independent):  T026 faces.py, T029 profile UI, T030 media rule
Then:                   T027 sync.py → T028 signals → T031 device-employee screen → T032 import
```

## Implementation Strategy

1. **MVP = Foundational + US2 + US1**: terminals register, admins approve them, and
   recognitions become attendance idempotently, including offline backlog and
   re-fetch. That is enough to retire `canopi-timekeeper` for attendance at a site
   that enrols faces on the device.
2. **Increment 2 = US3**: push employees and attendance face photos from the app.
3. **Increment 3 = US4**: snapshots with retention.
4. **Polish**: the simulator integration test, the production wiring, a load sanity
   check (with the owner's consent) and the live-terminal sign-off.

Each increment ends with its checkpoint tests and the local gates passing before any PR
to `develops`.
