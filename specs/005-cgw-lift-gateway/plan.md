# Implementation Plan: Canopi Gateway — FaceID and Lift Through One Connection

**Branch**: `005-cgw-lift-gateway` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-cgw-lift-gateway/spec.md`

## Summary

Nano accepts the Canopi Gateway (CGW) on `/cgw/`, under the frozen contract v1.0. It
runs in the same `ebkn` process as the 002 terminals (research R1).

- **The gateway** is a new trusted entity, `CgwGateway`. Its session follows the 002
  rules.
- **The FaceID terminal behind it** is a normal `EbknTerminal`, with a `gateway` link.
  It is reached through a `ChildConnection` that adds the routing tags, so every
  002/004 path is reused unchanged: sync, commands, logs, access (R4).
- **The lift board** is a new `LiftBoard`, with named floors:
  - access levels (004) gain floors;
  - each person's floors (the union of their levels) and their 004 validity dates are
    pushed with `setUserPower`, through a queue like 002's (R6, R7).
- **History, status, alerts and commands**:
  - lift events (`LiftOpen`, `LiftLog`) are stored and listed;
  - gateway status, alerts and commands are shown and run from a new **Gateways**
    page, under Access Control (R9, R10, R12).
- **A simulated gateway client** makes all of it testable before the hardware (R11).
- **Defaults accepted** by the owner on 2026-12-07 ("làm bước tiếp theo"):
  - alerts stay until acknowledged;
  - the 004 access-control permission governs;
  - direct mode gets a multi-floor warning.

## Technical Context

**Language/Version**: Python 3.12, Django 5.2

**Primary Dependencies**: all already installed:

- the 002 gateway: `websockets` 15, `defusedxml`;
- `django-auditlog`;
- HTMX and the Canopi theme.

**Storage**: PostgreSQL 16. There are 7 new tables and new fields on `EbknTerminal`
and `AccessLevel`, in migration `biometric 0009`.

**Testing**: Django `TestCase` with the scripted socket (002) and the new simulated
gateway client. The live check uses the real CGW, FID `HT2025010001` and the board.

**Target Platform**: Linux containers: web, the `ebkn` gateway service (one
replica), the scheduler, and nginx (`/cgw/`).

**Project Type**: Django monolith, the `biometric` app.

**Performance Goals**:

- a floor change reaches an online board within 1 minute (SC-003);
- a recognition goes through the same path as 002 (p99 under 3 s in the 002 load
  check);
- up to 5,000 people per gateway.

**Constraints**:

- **The contract governs**: there is no change to the message shapes.
- **The board is never asked to**: change its password, change its log callback, or
  wipe itself.
- **No fail-open.**
- **One request at a time** per device.
- **The 002 direct path is unchanged** (SC-007).

**Scale/Scope**:

- about 10 gateways per install;
- 9 modules or files new or changed in `biometric/cgw/` and `biometric/ebkn/`;
- about 8 screens or partials;
- 1 migration;
- 1 nginx location.

## Constitution Check

*GATE: must pass before Phase 0 research; re-checked after Phase 1 design.*

Constitution v1.1.0.

| Principle | How this feature complies | Status |
|---|---|---|
| I. Optional Modules Stay Optional | Everything is in `biometric`, which is not optional. No optional app is imported. The Devices menu (Biometric Devices + Gateways) uses the existing biometric guard. | PASS |
| II. Tested Change | Tests are written first for each story: session, routing, ACK, dedupe, child trust, the floor union and the `setUserPower` shape, removal, retries, history, status, alerts and commands. Tests use fixed dates. The 002 suite runs unchanged (SC-007). | PASS |
| III. Scoped and Secure by Default | **Data**: new models use `HorillaCompanyManager`. **Views**: `login_required`, `install_required`, `permission_required` (manage for writes), POST for every write. **Frames**: XML is parsed with `defusedxml` and capped at 2 MiB. **Credentials**: tokens are stored hashed. **The board password** is never handled (D26). | PASS |
| IV. Data and Upgrade Safety | One migration (0009), with no optional dependency. The 002 terminals are untouched (new nullable FK only). Upgrade: run `migrate`, add the nginx `/cgw/` location, restart `ebkn`. This goes in the CHANGELOG under Added, with an upgrade note (no Breaking change for existing installs). | PASS |
| V. Conventions and Quality Gates | Extends the 002 gateway (a `Connection` subclass, hooks) instead of a second stack. `HorillaModel` is used for admin-facing models; queue and event tables follow `EbknUserSync` and `EbknLog`. ruff, Black and isort pass. Commit `[ADD] BIOMETRIC:`. | PASS |
| Constraint: background jobs | No new scheduler job. Pushes and commands run in the `ebkn` process's poll hooks. | PASS |
| Workflow | Branch `005-cgw-lift-gateway` from `develops`; PR to `develops`. | PASS |

**Post-design re-check**: PASS. The only cross-cutting change is the path check in
`Gateway.handler`, and the 002 tests cover the unchanged `/ebkn/` behaviour.

## Project Structure

### Documentation (this feature)

```text
specs/005-cgw-lift-gateway/
├── spec.md
├── plan.md                 # this file
├── research.md             # R1–R12
├── data-model.md
├── contracts/
│   ├── cgw-nano.md         # Nano's side of the frozen contract v1.0
│   └── ui.md               # screens, permissions, readable texts
├── quickstart.md           # tests, simulated gateway demo, live check
├── checklists/requirements.md
└── tasks.md                # next: /speckit-tasks
```

### Source Code (repository root)

```text
biometric/
├── cgw/
│   ├── __init__.py
│   ├── session.py          # Register/Login/KeepAlive for gateways (002 rules)
│   ├── connection.py       # CgwSession (socket, routing by serial), ChildConnection, LiftConnection
│   ├── events.py           # ChildStatus, GwStatus, GwAlert, LiftLog, LiftOpen: store + ACK + dedupe
│   ├── liftxml.py          # build / parse lift requests and responses (contract §4)
│   ├── lift_sync.py        # LiftUserSync queue, floor push and removal, drain per board
│   ├── commands.py         # CgwCommand runner: GetGwStatus, SetGwConfig, RebootGw
│   └── simulator.py        # simulated gateway client (tests, demo)
├── ebkn/gateway.py         # handler routes /cgw/ to CgwSession; by_board map
├── ebkn/session.py         # mark_stale skips terminals behind a gateway
├── ebkn/sync.py            # mark_many also queues lift rows for terminals behind a gateway
├── access.py               # Resolver gains floors; floors_for(); lift validity window
├── access_forms.py         # LevelForm floors; FloorFormSet; GwConfigForm
├── cgw_views.py            # Gateways list/page, board page, history, actions
├── signals.py              # floor / level-floor / board receivers → lift queue
├── models.py               # CgwGateway, LiftBoard, LiftFloor, LiftUserSync, LiftUserState,
│                           #   LiftEvent, GwAlert, CgwCommand; EbknTerminal.gateway…; AccessLevel.floors
├── migrations/0009_cgw_lift.py
├── management/commands/cgw_simulate.py
├── sidebar.py              # Access Control (rules only)
├── devices_sidebar.py      # Devices menu: Biometric Devices + Gateways
├── urls.py                 # + cgw/ routes
├── templates/biometric/cgw/   # gateways, gateway, board, history, partials
├── templates/biometric/access/level_form.html   # step 2 "Terminals & floors"
├── templates/biometric/access/employee_access.html  # lift block
└── tests/test_cgw_*.py
docker/nginx.conf, docker-compose.prod.yml   # location /cgw/
CHANGELOG.md
```

**Structure Decision**: a `biometric/cgw/` package beside `biometric/ebkn/`. It plugs
into the same `Gateway` object through the path route, the `by_terminal` and
`by_board` maps and the poll hooks. The FaceID terminal behind a gateway stays an
ordinary 002 terminal.

## Complexity Tracking

No constitution violations to justify.
