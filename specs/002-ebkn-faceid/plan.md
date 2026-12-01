# Implementation Plan: EBKN FaceID Terminal Integration

**Branch**: `002-ebkn-faceid` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-ebkn-faceid/spec.md`

## Summary

Add "EBKN FaceID" (FID M50/F500, XML over WebSocket, terminal-initiated) as a device
type of the existing Biometric module. The production Node service
`canopi-timekeeper` is the behavioural reference: its session/trust rules, ack-after-
store, per-terminal serialised requests and offline sync queue.

The design rests on six points:

- **A dedicated gateway process.** `run_ebkn_gateway` is an asyncio WebSocket server,
  run as its own one-replica Compose service (`ebkn`), because gunicorn/WSGI cannot
  hold sockets.
- **The database is the queue.** Web and gateway share work through the database
  (`EbknUserSync`, `EbknCommand`), with a Redis wake-up and a 5 s polling fallback.
- **One set of attendance rules.** Recognitions are stored idempotently
  (`EbknLog` + unique constraints), acknowledged, then applied through the existing
  `clock_in`/`clock_out` path with the module's four direction modes.
- **Snapshots ride existing protection.** They are stored as an `ImageField` and
  protected by the existing per-file `media_access` authorisation. An env setting
  (`HORILLA_EBKN_SNAPSHOT_DAYS`, default 90) and a daily scheduler job handle
  retention, which is the owner's Q1 answer.
- **A separate face photo.** A dedicated `EmployeeFacePhoto` with permission
  `manage_face_enrolment` is the owner's Q2 answer. It is prepared to JPEG ≤ 32 KB
  before enrolment.
- **Safe input handling.** `defusedxml` parses XML, terminal tokens are stored as
  hashes, frames have a size cap, and production uses wss behind nginx.

## Technical Context

**Language/Version**: Python 3.12 (Docker image), Django 5.2

**Primary Dependencies**:

- existing: Django, asgiref, Pillow, redis-py;
- new (pinned exact): `websockets==15.0.1` (BSD-3) and `defusedxml==0.7.1` (PSF);
- reference only (not shipped): `../canopi-timekeeper/server/*.js`.

**Storage**:

- PostgreSQL: new tables in the `biometric` app (one schema migration) plus a unique
  constraint on `BiometricEmployees(device, user_id)`.
- Media volume: snapshots and face photos, served via `protected_media` /
  `media_access`.

**Testing**: Django `TestCase`/`TransactionTestCase` in `biometric/tests/`. The handler
tests use a fake socket, and an integration test drives a real gateway on a random port
with `biometric/ebkn/simulator.py`. The live-terminal steps are in quickstart §3.

**Target Platform**: Linux containers. The terminals reach the gateway on the LAN
(development) or through nginx `wss://<domain>/ebkn/` (production).

**Project Type**: Django monolith, plus one new long-running service.

**Performance Goals**:

- ≥ 20 concurrent terminals (SC-009);
- recognition to attendance in ≤ 10 s (SC-001);
- queue drained ≤ 5 min after reconnect (SC-006).

**Constraints**:

- one request in flight per terminal;
- terminal `UserID` numeric 1–99999999;
- face JPEG ≤ 32 KB;
- terminal time is local despite the `Z` suffix (R10);
- messages ≤ 2 MiB;
- the gateway must be a single replica.

**Scale/Scope**:

- about 8 new models;
- 1 management command, 1 Compose service and an nginx location;
- 6 screen changes (`contracts/ui.md`);
- about 10 protocol messages.

## Constitution Check

*GATE: must pass before Phase 0 research; re-checked after Phase 1 design.*

Constitution v1.1.0.

| Principle | How this feature complies | Status |
|---|---|---|
| I. Optional Modules Stay Optional | All code lives in `biometric`; attendance is reached via `apps.is_installed("attendance")`, and without it logs are only stored (spec edge case). The gateway exits cleanly if `biometric` is disabled. No new unguarded cross-module import. `biometric` itself is not added to `OPTIONAL_APPS` (separate decision). | PASS |
| II. Tested Change | Written first: codec, session/trust, ack-after-store, idempotency (SC-003), direction modes, queue end-state, face prep and no-retry, media access allowed/denied, retention, plus a simulator integration test. Live-device steps in quickstart §3. | PASS |
| III. Scoped and Secure by Default | Terminals: serial validation, hashed tokens with constant-time compare, admin approval, re-register → pending, block. Untrusted XML through `defusedxml`; frame size cap. All admin actions are POST with permission checks and audit. Snapshots and face photos are served only through `media_access` (never open prefixes). New permission `manage_face_enrolment`. Company scoping via `HorillaCompanyManager` on the device. | PASS |
| IV. Data and Upgrade Safety | One schema migration adding tables and a constraint. Before adding the `(device, user_id)` unique constraint, the migration checks for existing duplicates and fails with a clear message rather than deleting data. No data is dropped. CHANGELOG gets an **Added** entry plus the upgrade note (new service; nginx location for prod). | PASS |
| V. Conventions and Quality Gates | `HorillaModel`, existing biometric CBV/HTMX views extended, `register_job` for retention, settings via env and `.env.dist`. New deps pinned exactly and license-checked. ruff/Black/isort. `[ADD] BIOMETRIC:` commits. | PASS |
| Constraint: background jobs only in `run_scheduler` | The retention cleanup is a scheduler job. The gateway is a **network server, not a background job**; see Complexity Tracking. | PASS (justified) |
| Workflow | Branch `002-ebkn-faceid` from `develops`; PR to `develops` only; Spec Kit flow, with clarifications Q1/Q2 answered. | PASS |

**Post-design re-check (after Phase 1)**: all gates PASS.

- `data-model.md` adds no destructive change.
- The contracts keep every existing biometric screen and behaviour; EBKN is additive.
- The single-replica requirement is enforced in Compose and documented.

## Project Structure

### Documentation (this feature)

```text
specs/002-ebkn-faceid/
├── spec.md                 # with Clarifications (Q1 retention, Q2 face photo)
├── plan.md                 # this file
├── research.md             # R1–R10
├── data-model.md           # EbknTerminal, EbknLog, EbknUserSync, EbknUserState, EbknCommand,
│                           # EbknUnknownAttempt, EmployeeFacePhoto (+ BiometricEmployees constraint)
├── quickstart.md           # automated, simulator, live terminal, prod wiring
├── contracts/
│   ├── terminal-protocol.md
│   ├── gateway-ops.md
│   └── ui.md
├── checklists/requirements.md
└── tasks.md                # next: /speckit-tasks
```

### Source code (repository root)

```text
biometric/
├── models.py                      # + "ebkn" type, unique (device, user_id), new models
├── migrations/00NN_ebkn_terminals.py
├── ebkn/                          # new package
│   ├── __init__.py
│   ├── codec.py                   # defusedxml parse, message builders, time + name encoding (R10)
│   ├── session.py                 # Register/Login/KeepAlive rules (pure, testable)
│   ├── logs.py                    # store → ack → apply (idempotent), direction modes (R4)
│   ├── sync.py                    # EbknUserSync processing, desired-state, face prep (R6)
│   ├── commands.py                # sync_time / fetch_logs / import_users
│   ├── gateway.py                 # asyncio server: connections, per-terminal queue, wake-up
│   ├── faces.py                   # Pillow: orient, crop, resize, JPEG ≤ 32 KB
│   └── simulator.py               # scripted test terminal (tests + manual QA)
├── management/commands/run_ebkn_gateway.py
├── scheduler.py                   # + trim_ebkn_snapshots (register_job, daily)
├── signals.py                     # employee/face-photo/mapping changes → EbknUserSync
├── views.py, cbv/, urls.py        # EBKN actions, unknown terminals, unmatched logs, import
├── forms.py                       # EBKN fields; face photo form
├── templates/biometric/ebkn/…     # partials for the screens in contracts/ui.md
└── tests/test_ebkn_*.py           # codec, session, logs, sync, faces, media, retention, integration
base/media_access.py               # face photo rule: manage_face_enrolment or the employee themselves
employee/templates/… (profile tab) # "Attendance face photo" section (guarded by app_installed)
attendance/templates/… (activity)  # snapshot thumbnail (guarded)
docker-compose.yml                 # + ebkn service (8770 published, dev)
docker-compose.prod.yml            # ebkn without published port
docker/nginx.conf                  # location /ebkn/ (websocket upgrade)
.env.dist, horilla/settings/base.py# HORILLA_EBKN_* settings
requirements.txt                   # websockets==15.0.1, defusedxml==0.7.1
CHANGELOG.md                       # Unreleased → Added
```

**Structure Decision**: extend the existing `biometric` app and add one subpackage,
`biometric/ebkn/`. The protocol and gateway code sit together there; views and models
follow the module's existing layout.

## Phasing (input to /speckit-tasks)

1. **Foundation**:
   - dependencies and settings;
   - models and migration;
   - codec;
   - gateway skeleton with session (Register / Login / KeepAlive);
   - Compose service.
2. **US2, terminal management (P1)**: add/approve/block, unknown terminals, status,
   time sync, fetch logs. It goes first because US1 needs trusted terminals.
3. **US1, attendance (P1)**: TimeLog store → ack → apply, duplicates, unmatched logs
   and mapping, direction modes.
4. **US3, push employees (P2)**: face photo model and permission, sync queue and
   signals, face prep, import users.
5. **US4, snapshots (P3)**: store, display, media access, retention job.
6. **Polish**:
   - the nginx/prod overlay;
   - CHANGELOG;
   - the simulator integration test;
   - the live-terminal quickstart;
   - the gates.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| A new long-running service (`ebkn`) beside web and scheduler | Terminals initiate and hold WebSocket connections; gunicorn `gthread` (WSGI) cannot serve them, and the protocol needs one owner per terminal socket and request queue (R1). | Running it inside `run_scheduler` would mix a network server into the job runner and couple its restarts to jobs. Channels/ASGI for the whole app is a platform change for one endpoint. Keeping the Node bridge was rejected by the owner. |
| Two new dependencies | WebSocket server and safe XML parsing of untrusted input. | Hand-rolled WebSocket framing or stdlib XML on untrusted input is less safe and more code to maintain. |
