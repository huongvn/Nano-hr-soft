# Handoff: 002-ebkn-faceid (updated 2026-12-01, late evening)

Branch `002-ebkn-faceid`. Nothing is committed (the owner has not asked).

## Status: all done except T041 (live terminal); see live-check.md

The MVP is Setup, Foundational, US2 and US1. Tasks T001–T022 are marked `[X]`
in `tasks.md`.

| Area | Files | Tests |
|---|---|---|
| Codec | `biometric/ebkn/codec.py` | `test_ebkn_codec` (10) |
| Session / trust | `biometric/ebkn/session.py` | `test_ebkn_session` (15) |
| Gateway | `biometric/ebkn/gateway.py`, `wake.py`, `management/commands/run_ebkn_gateway.py` | `test_ebkn_gateway` (5) |
| US1 logs → attendance | `biometric/ebkn/logs.py` | `test_ebkn_logs` (17) |
| US2 commands | `biometric/ebkn/commands.py` (sync_time, fetch_logs) | `test_ebkn_commands` (5) |
| US2 / T022 screens | `biometric/ebkn_views.py`, `urls.py`, `forms.py`, `templates/biometric/ebkn/*` | `test_ebkn_admin` (17) |

- The gates (ruff 0.16.5, Black 24.4.2, isort 5.13.2) pass on the changed files.
- The full `biometric attendance` suites pass: **388 tests OK** (188 s,
  `--keepdb`).
- `manage.py check` passes with the owner's `HORILLA_DISABLED_APPS`.
- `makemigrations --check` reports no drift.
- **Smoke test** of the real gateway (temporary, port 8799, inside the web
  container):
  - an unknown serial got `Fail` and was listed;
  - SIGTERM shut the gateway down cleanly;
  - the temporary files and the `fhui-SIM-1` row were removed afterwards.

## Decisions made during implementation

The docs were updated to match:

- **AttendStat.** The protocol values are Duty On/Off, Overtime On/Off, Go Out
  On/Off, In and Out. "Go Out On" is read as out and "Go Out Off" as in.
- **Door and alarm actions.** Actions such as `ProgOpen`, `Tamper`, `VerifyFail` and
  `InvalidTZ`:
  - with a user, they are stored but never applied;
  - without a user (`UserID` 0 or empty), they are acknowledged and not stored, so
    the terminal stops re-sending them.
- **Audit (FR-024).** Approve/block/unblock write a done `EbknCommand` row.
- **Model bases.** `EbknLog`, `EbknUserState`, `EbknCommand` and
  `EbknUnknownAttempt` are plain `models.Model` (machine-written). `EbknTerminal`
  and `EmployeeFacePhoto` use `HorillaModel`.
- **New field.** `EbknTerminal.terminal_type`.
- **Screens.** The EBKN screens live in `biometric/ebkn_views.py` rather than the
  2,700-line `views.py`.
- **Generic actions.** The card's "Fetch Logs" opens the EBKN date-range form; "Test"
  shows online or not connected.

## US3 (T023–T032): done

| Area | Files | Tests |
|---|---|---|
| Face preparation | `biometric/ebkn/faces.py` | `test_ebkn_faces` (5) |
| Sync queue | `biometric/ebkn/sync.py`, `biometric/signals.py`, migration `0004_ebkn_sync_by_user_id` (applied to the dev DB) | `test_ebkn_sync` (16) |
| Face photo and access | `biometric/media_rules.py`; path-rule registry in `base/media_access.py`; profile section (`ebkn-face-photo`); include in `horilla_theme/templates/tabs/personal_tab.html` | `test_ebkn_face_photo_access` (7) |
| Terminal employees and import | `ebkn_views.py`, templates `terminal_employees.html` and `import_users.html` | `test_ebkn_terminal_employees` (7), plus import in `test_ebkn_commands` |

After US3, the `biometric attendance base employee` suites pass: **797 tests OK**
(431 s, `--keepdb`).

Decisions:

- **Queue key.** The queue is keyed by the terminal user ID, not the employee: the row
  must survive the mapping or employee being deleted.
- **Removed photo.** When a photo is removed after a face was accepted, the user is
  deleted and set again, because no request removes only a face.
- **"Device Not Ready".** An `EnrollFaceByPhoto` reply of "Device Not Ready" keeps the
  row queued for a retry. `Fail` with `Reason` marks the face rejected, and it is not
  retried until the photo changes.
- **Media rules.** `base` exposes `register_path_rule`; `biometric` registers the face
  photo rule there, so `base` never imports `biometric` (Principle I).

## US4 (T033–T035): done

| Area | Files | Tests |
|---|---|---|
| Store the snapshot | `_snapshot` in `biometric/ebkn/logs.py` | `test_ebkn_snapshots` (7) |
| Access (U1) | `snapshot_rule` in `biometric/media_rules.py` | same |
| Show it | `biometric/attendance_ext.py` | same |
| Retention | `trim_ebkn_snapshots` in `biometric/scheduler.py` | same |

- **Store.** `LogImage` is verified as a JPEG; a bad image logs a warning and the log
  is still stored.
- **Access (U1).** The snapshot is visible to the employee, their reporting manager
  and holders of `attendance.view_attendance`. A user with only `view_ebknlog` is
  refused.
- **Show it.** `attendance_ext.py` injects `ebkn_snapshots_html` into
  `AttendanceActivity` through `_inherit`, and adds a body row to
  `AttendanceDetailView` through `HorillaViewInheritMixin`. It is loaded only when
  attendance is installed, and attendance's code and templates are untouched.
- **Retention.** The job is `biometric.trim_ebkn_snapshots`, a cron at 02:30; it is
  listed by `run_scheduler --list`.

## Polish (T036, T037, T039, T040): done

- **T036.** `biometric/ebkn/simulator.py`
  (`python -m biometric.ebkn.simulator --url ... --serial ... --punch ...`) and
  `test_ebkn_integration` (3 tests). These drive the real gateway on a real
  localhost socket. They pass: register → pending → approve → push → punch (< 10 s)
  → offline burst re-sent counted once → block closes; plus the three offline edits
  that end in the app's state (C2).
- **T037.**
  - `docker-compose.prod.yml` gets the `ebkn` service: one replica, no published
    port, prod environment.
  - `docker/nginx.conf` gets `location /ebkn/` (WebSocket upgrade, Docker resolver
    so nginx still starts while the gateway restarts); `nginx -t` passes.
  - `DeploymentWiringTests.test_ebkn_gateway_is_one_replica_proxied_by_nginx` is
    added.
- **T039.** CHANGELOG: an Unreleased → Added entry with the upgrade steps.
- **T040.**
  - ruff, Black and isort pass.
  - The `biometric attendance base employee` suites pass: **804 tests OK**.
  - `manage.py check` passes.
  - `makemigrations --check` shows one drift, in
    `whatsapp.WhatsappCredientials.meta_app_secret`. That app is not touched by this
    feature, so the drift was already there.

## Next

1. Done: `TIME_ZONE=Asia/Ho_Chi_Minh` is set in `.env` and the containers were
   restarted (2026-12-02).
2. **T041**: point the real terminal at `ws://<host LAN IP>:8770/` and run
   quickstart Q1–Q8.
3. **Uncommitted**: the simulator fix (stop on a refused Register),
   `biometric/tests/load_ebkn.py`, `live-check.md`, the T038 tick. Commit when the
   owner asks.

## Environment notes

- The `ebkn` image is built and the `ebkn` service runs (healthy). `websockets` and
  `defusedxml` are installed only in the running web and scheduler
  containers (they survived the reboot because the containers were started, not
  recreated). Rebuilding the image makes them permanent.
- After a reboot, start the stack with
  `docker start nano-hr-soft-db-1 nano-hr-soft-redis-1 nano-hr-soft-web-1`.
  `docker compose up -d` would try to build the new `ebkn` image.
- Tests: always pass `--keepdb`. Creating the test database from scratch can take
  around 6 minutes.
