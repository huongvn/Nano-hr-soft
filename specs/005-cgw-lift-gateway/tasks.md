---
description: "Task list for the Canopi Gateway (CGW) integration"
---

# Tasks: Canopi Gateway — FaceID and Lift Through One Connection

**Input**: `specs/005-cgw-lift-gateway/`, which holds:

- `spec.md`, `plan.md`;
- `research.md` (R1–R12), `data-model.md`;
- `contracts/cgw-nano.md`, `contracts/ui.md`;
- `quickstart.md`.

The normative contract is `../canopi-timekeeper-gw/docs/integration-nano-hr-soft.md`
v1.0.

**Tests**: required by constitution Principle II. Write each story's tests first and
watch them fail.

- Tests use fixed dates.
- Gateway behaviour is driven through the scripted socket from 002
  (`biometric/tests/ebkn_fake.py`) and the new simulated gateway.

**Conventions**:

- **Tests**:
  `docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 python manage.py test biometric --keepdb --noinput`
- **After gateway code changes**: `docker restart nano-hr-soft-ebkn-1`.
- **After template or view changes**: gunicorn HUP.
- **Test resources** created for checks use `fhui`/`F001` names and are deleted
  afterwards.

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

- [X] T001 Run the `biometric` suite for a green baseline, and note the count in
  `specs/005-cgw-lift-gateway/live-check.md` (new file, "Baseline" section).
- [X] T002 Create the package `biometric/cgw/__init__.py`, with a docstring that
  points to the contract and to `specs/005-cgw-lift-gateway/`.

---

## Phase 2: Foundational (blocking all stories)

- [X] T003 Add the models to `biometric/models.py` exactly as in data-model.md.
  - **`CgwGateway(HorillaModel)`**:
    - `serial` Char(32), unique, `CGW-` + 12 hex;
    - `name` Char(100);
    - `company_id` FK, null;
    - `state` (`pending` / `approved` / `blocked`), `state_reason` Char(255),
      `token_hash` Char(64);
    - `connected`, `last_seen`, `last_ip`;
    - `firmware` Char(64);
    - `status` JSON, `status_at`;
    - `lift_mode` (`enable` / `direct` / "").
  - **`EbknTerminal`**: add `gateway` FK `CgwGateway`, null, SET_NULL;
    `online_via_gateway` Bool, default False; `child_firmware` Char(64).
  - **`LiftBoard(HorillaModel)`**:
    - `gateway` FK, null, SET_NULL;
    - `serial` Char(40), unique, `LIFT-` + 16 hex;
    - `device_key` Char(16), `name` Char(100), `company_id` FK, null;
    - `state`, `online`, `last_seen`, `firmware`.
  - **`LiftFloor`**:
    - `board` FK CASCADE;
    - `door_id` PositiveSmallInt 1–64, unique per board (constraint);
    - `name` Char(60), required;
    - `is_lobby` Bool.
  - **`AccessLevel.floors`**: M2M `LiftFloor`, blank.
  - **`LiftUserSync`**:
    - `board` FK CASCADE, `user_id` Char(100), unique `(board, user_id)`;
    - `employee` FK, null, SET_NULL;
    - `version` default 1, `attempts`, `last_error` Text, `updated_at` auto.
  - **`LiftUserState`**:
    - `board`, `user_id` (unique per board), `employee` FK, null;
    - `floors` JSON `[]`, `begin` and `end` Char(19), `present` Bool;
    - `result` (`synced` / `failed` / `removed`), `reason` Char(255), `synced_at`.
  - **`LiftEvent`**:
    - `board`, `kind` (`open` / `log`), `trans_id` BigInt, unique
      `(board, trans_id)`;
    - `time`, `user_id`, `employee` FK, null;
    - `floors` JSON, `trigger`, `result`, `reason`;
    - `alarm_code` SmallInt, null;
    - `fid_log_id`, `latency_ms` (null);
    - `raw` JSON, `created_at`;
    - indexes `(board, time)` and `(employee, time)`.
  - **`GwAlert`**:
    - `gateway` FK CASCADE, `trans_id` BigInt, unique per gateway;
    - `code` Char(40), `detail` Text, `time`;
    - `acknowledged_by` FK User, null; `acknowledged_at`, null.
  - **`CgwCommand`**:
    - `gateway` FK CASCADE;
    - `kind` choices as data-model.md;
    - `args` JSON, `status`, `result` JSON;
    - `requested_by`, `created_at`, `finished_at`.

  New admin-facing models use `HorillaCompanyManager` where they have a company.
- [X] T004 Generate `biometric/migrations/0009_cgw_lift.py`. Its dependencies must be
  only `biometric 0008` and the base, employee and auth migrations already used. Then
  `migrate`.
- [X] T005 [P] Register auditlog for `CgwGateway`, `LiftBoard`, `LiftFloor` and
  `GwAlert` in `biometric/apps.py` `_register_audit()`. Add `floors` to `AccessLevel`'s
  `m2m_fields`.
- [X] T006 [P] Add the simulated gateway client in `biometric/cgw/simulator.py`
  (research R11): an asyncio client using `websockets` and `codec`.
  - It registers or logs in as a CGW serial, and sends `KeepAlive`, `ChildStatus` for
    one FID and one LIFT, `GwStatus`, `GwAlert`, `TimeLog_v2`, `LiftOpen` and
    `LiftLog` (TransIDs increasing).
  - It answers FID requests with `Result=OK`, and lift requests with `GwResult=OK`,
    `HttpStatus=200`, `result=true`.
  - It buffers events offline and replays them in order.
  - It records every frame it received.

  Also add an in-process `ScriptedCgw` helper in `biometric/tests/cgw_fake.py`, on the
  pattern of `ebkn_fake.ScriptedTerminal`, for unit tests.
- [X] T007 [P] Write the test builders in `biometric/tests/cgw_fixtures.py`:
  - `make_gateway`, `make_child_fid` (an `EbknTerminal` with a gateway, plus its
    `BiometricDevices`);
  - `make_board`, `make_floors`;
  - employees enrolled on the FID child;
  - users with and without `manage_access_control`;
  - the 004 `AccessWorld` reused where helpful.

**Checkpoint**: the migration applies, and the baseline suite is still green.

---

## Phase 3: User Story 1 - Connect and approve a gateway and its devices (P1) 🎯 MVP

**Goal**: gateways and their devices connect, are approved separately, and show
status.

**Independent test**: approve a simulated gateway and its two devices; status and
last seen update; a device's data is accepted only after approval.

### Tests for User Story 1 (write first)

- [X] T008 [P] [US1] Write `biometric/tests/test_cgw_session.py`:
  - Register of an unknown serial → `Fail` plus an unknown attempt
    (`terminal_type=CGW`);
  - Register of a known pending serial → a token;
  - an approved gateway registering again → pending;
  - Login `OK`, `FailUnknownToken`, `FailAccessDenied`;
  - KeepAlive answer fields;
  - the newest connection wins (the older is closed);
  - a stale gateway is marked disconnected.
- [X] T009 [P] [US1] Write `biometric/tests/test_cgw_routing.py`:
  - a first `ChildStatus` for an FID serial creates a pending `EbknTerminal` with a
    gateway and a `BiometricDevices` row in the gateway's company;
  - for a `LIFT-…` serial it creates a pending `LiftBoard`;
  - `ChildStatus`, `GwStatus` and `GwAlert` are ACKed while devices are pending, with
    `DeviceSerialNo` + `TransID` + `OK`;
  - an older `LastSeen` does not overwrite;
  - a device moving to another gateway moves its FK and keeps its state;
  - `/ebkn/` connections behave exactly as before (002 regression).
- [X] T010 [P] [US1] Write `biometric/tests/test_cgw_views.py` (US1 part):
  - the Gateways list and the unknown-gateways panel with its Add action;
  - the gateway page lists its devices with pills;
  - approve, block and unblock for the gateway and each child (POST only, `manage`
    required, recorded in `CgwCommand`);
  - `view` users see the page without the actions;
  - company scoping.

### Implementation for User Story 1

- [X] T011 [US1] Write `biometric/cgw/session.py` (R2): `register`, `login`,
  `keep_alive`, `touch`, `disconnected`, `mark_stale`, `mark_all_disconnected` and
  `trust_of`, for `CgwGateway`, following the 002 `session.py` rules. Hash the token
  with the existing `hash_token`.
- [X] T012 [US1] Write `CgwSession` in `biometric/cgw/connection.py` (R1, R4):
  - per-socket state: the gateway id, serial and trust;
  - `handle_frame`: parse with `codec.parse`, then route by `DeviceSerialNo` as in
    contracts/cgw-nano.md;
  - Register, Login and KeepAlive for the CGW serial;
  - the newest connection wins, through `gateway.by_gateway`.

  In `biometric/ebkn/gateway.py`, `Gateway.handler` sends paths starting with `/cgw`
  to `CgwSession`, and other paths go to the existing code unchanged. Add the
  `by_gateway` and `by_board` maps, and make `refresh_trust` also refresh gateway
  sockets.
- [X] T013 [US1] Write the `ChildStatus` and `GwStatus` handlers in
  `biometric/cgw/events.py`:
  - **Child creation**: an unknown FID creates an `EbknTerminal` (pending, gateway
    set) and a `BiometricDevices(machine_type="ebkn")` in the gateway's company. An
    unknown LIFT creates a `LiftBoard`.
  - **Updates**: set online, last seen and firmware, and the gateway FK.
  - **Always ACK**, and ignore older data.
  - **`GwStatus`**: store `status`, `status_at`, `firmware` and `lift_mode`.
- [X] T014 [US1] In `biometric/ebkn/session.py`, `mark_stale` skips terminals with a
  `gateway`. Their `connected` follows the gateway socket and
  `online_via_gateway` (R4).
- [X] T015 [US1] Add the views in `biometric/cgw_views.py` and the routes under `cgw/`
  in `biometric/urls.py`:
  - the gateways list with the unknown panel, and Add, which prefills the serial and
    company;
  - the gateway page;
  - approve, block and unblock for the gateway and its children.

  Every view uses `login_required`, `install_required` and the permissions of
  contracts/ui.md; every write is a POST and is recorded as a `CgwCommand` audit row.
- [X] T016 [US1] Add the templates in `biometric/templates/biometric/cgw/`:
  `gateways.html` and `gateway.html`, with the header, devices and actions. Reuse
  `biometric/access/_status.html` for pills (add the `pending`, `blocked`, `online`
  and `offline` states). Theme classes only.
- [X] T017 [US1] Add a **Gateways** submenu to the Access Control menu in
  `biometric/sidebar.py`, with `match_prefixes` `/biometric/cgw/`.
- [X] T018 [P] [US1] Add `location /cgw/` to `docker/nginx.conf`, with the same
  upstream, headers and `proxy_read_timeout 120s` as `/ebkn/`. Check the production
  overlay `docker-compose.prod.yml` mounts it.
- [X] T019 [US1] Make T008–T010 pass, and run the full `biometric` suite.

**Checkpoint**: gateways and devices can be approved and monitored.

---

## Phase 4: User Story 2 - Attendance and access through the gateway (P1)

**Goal**: the FaceID terminal behind a gateway works exactly like a 002 terminal.

**Independent test**: enrol, recognise, send duplicates and replay through a simulated
gateway → attendance is counted once each, in order.

### Tests for User Story 2 (write first)

- [X] T020 [P] [US2] Write `biometric/tests/test_cgw_child_fid.py`:
  - **Trust**: the child connection is registered in `by_terminal` only while the
    gateway is trusted, the child approved, and the child online.
  - **The sync path**: a 002 sync drain sends `SetUserData` carrying the child
    `DeviceSerialNo`. The answer is matched by name and serial.
  - **`TimeLog_v2`**: stored, applied and ACKed with `DeviceSerialNo` + `TransID`.
    Old `TimeLog` without `TransID` → ACK without it, dedupe by `LogID`. A duplicate
    is ACKed `OK` and counted once.
  - **An unapproved child**: no ACK, nothing stored.
  - **Replay**: three buffered logs arrive in order.
  - **Child offline**: a `Result=Fail` + `Reason=DeviceOffline` answer keeps the sync
    row queued with the reason.
  - **004 access**: zones and `TimeSet` reach the child.

### Implementation for User Story 2

- [X] T021 [US2] Write `ChildConnection` in `biometric/cgw/connection.py`:
  - `send()` inserts `<DeviceSerialNo>`/`<TerminalType>` after `<Message>` when
    absent, then writes to the parent socket;
  - `inflight` is per child.

  `CgwSession` forwards frames whose serial is a child FID to
  `gateway.handle_frame(child_conn, …)`, but never Register or Login. It binds and
  unbinds the child in `gateway.by_terminal` as trust and online change. It runs the
  `LOGIN_HOOKS` when a child becomes trusted.
- [X] T022 [US2] In `biometric/templates/biometric/ebkn/card_details.html`, add a
  "Via gateway CGW-…" line with a link, for terminals with a gateway. Unknown-terminal
  handling for FIDs behind a gateway stays in `ChildStatus`.
- [X] T023 [US2] Make T020 pass. Run the 002 and 004 suites to show they are
  unchanged (SC-007).

---

## Phase 5: User Story 3 - Give people the floors they may use (P2)

**Goal**: named floors; levels give floors; each person's union of floors and their
validity reach the board.

**Independent test**: a level with floors 1 and 5, assigned to an employee → the board
receives exactly that entry. Removing the level → the board is told to remove them.

### Tests for User Story 3 (write first)

- [X] T024 [P] [US3] Write `biometric/tests/test_cgw_liftxml.py`:
  - `build("setUserPower", …)` produces exactly the XML in contracts/cgw-nano.md:
    repeated `doorPower`, escaped `Name`;
  - an empty list → `Empty="Yes"`;
  - building `setPassword`, `setLogCallBack`, `resetDevice`, `deleteAllUserPower` or
    `deleteAllUserManager` raises;
  - `parse_response` handles:
    - OK and `result true`;
    - `GwResult OK` with `result false` plus a `message`;
    - `Fail` with `Reason`;
    - `Timeout`;
    - `DeviceOffline`.
- [X] T025 [P] [US3] Write `biometric/tests/test_cgw_floors.py`:
  - `floors_for` returns the union over employee, department and company levels;
  - the validity window:
    - validity off → 2000-01-01 00:00:00 … 2099-12-31 23:00:00;
    - on → `valid_from` 00:00:00 … the day after `valid_to`, 00:00:00;
    - an override wins;
  - only employees enrolled on the same gateway's FID count;
  - the direct-mode warning detects more than one non-lobby floor.
- [X] T026 [P] [US3] Write `biometric/tests/test_cgw_lift_sync.py`, with the scripted
  CGW:
  - a drain sends one `setUserPower` per queued user, with `opType 1`, `cardSN` =
    user ID, `timeGroup 0`, `passTimes 0` and the sorted floors;
  - no floors, inactive or unenrolled → `opType 0`;
  - `result false` keeps the row with the reason;
  - a re-mark during the push keeps it queued;
  - a face enrolment failure does not block it;
  - one request at a time per board;
  - **signals**: changing a level's floors, a floor, the 004 assignments, validity or
    enrolment queues exactly the affected `(board, user)` rows.
- [X] T027 [P] [US3] Add to `biometric/tests/test_cgw_views.py` (US3 part):
  - the floors editor (1–64, unique, at most one lobby);
  - the level wizard step 2 saves floors, and the Review lists them;
  - the direct-mode warning shows;
  - the board page lists people with floors, window and sync state, plus Re-send;
  - the employee access page shows a lift block.

### Implementation for User Story 3

- [X] T028 [US3] Write `biometric/cgw/liftxml.py` (R6, contract §4):
  - an allowlist of the APIs Nano uses;
  - `build(name, payload, serial)`;
  - `parse_response(message)` → a result object with `ok`, `board_ok`, `reason`,
    `message` and `data`.
- [X] T029 [US3] In `biometric/access.py`:
  - `Resolver` loads level floors;
  - `floors_for(employee, board)`;
  - `lift_window(employee)` → `(begin, end)` strings;
  - `direct_mode_warning(employee or level, board)`.
- [X] T030 [US3] Write `LiftConnection` in `biometric/cgw/connection.py`, registered
  in `gateway.by_board` while the gateway is trusted, the board approved and online.
  Route lift responses to it by name and serial.
- [X] T031 [US3] Write `biometric/cgw/lift_sync.py` (R7):
  - `mark_lift(pairs)`, a bulk version bump or insert;
  - `_plan(row)` computes the entry or the removal;
  - `drain(gateway, board_id)` runs under a board `op_lock`, records `LiftUserState`,
    and dequeues only on version match;
  - `LOGIN_HOOKS` and `POLL_HOOKS` registration, like `ebkn/sync.py`.
- [X] T032 [US3] Hook into the existing marking:
  - in `biometric/ebkn/sync.py` `mark_many` (and `mark_dirty`), also mark lift rows
    for terminals with a gateway that has approved boards;
  - in `biometric/signals.py`, add receivers for `AccessLevel.floors` `m2m_changed`,
    `LiftFloor` save and delete, and `LiftBoard` approval → `mark_lift`.
- [X] T033 [US3] Add the board page with the floor formset and the "people on the
  board" table, with Re-send:
  - `biometric/cgw_views.py`;
  - `biometric/access_forms.py` (`FloorFormSet`);
  - `biometric/templates/biometric/cgw/board.html`.
- [X] T034 [US3] Extend the 004 level wizard:
  - in `biometric/access_forms.py`, `LevelForm.floors` grouped by board;
  - in `biometric/templates/biometric/access/level_form.html`, step 2 becomes
    "Terminals & floors", the Review lists the floors, and the direct-mode warning
    shows;
  - in `biometric/templates/biometric/access/employee_access.html`, add a lift block
    per board.
- [X] T035 [US3] Make T024–T027 pass.

---

### Owner update 2026-12-07: Devices menu

- [X] T051 [US3] Write the menu test first in `biometric/tests/test_devices_menu.py`:
  the sidebar shows a **Devices** menu right after Attendance with Biometric Devices
  and Gateways; Attendance no longer lists Biometric Devices; Access Control lists
  only Schedules, Access levels and Validity dates; a user with neither right sees no
  Devices menu.
- [X] T052 [US3] Let a `SIDEBARS` entry name a module as `app:module` in
  `horilla/config.py` (plain names unchanged); add `"biometric:devices_sidebar"`
  after `"attendance"` in `horilla/settings/base.py`; create
  `biometric/devices_sidebar.py` (MENU "Devices", icon
  `biometric/images/devices.svg`) and move both submenus there from
  `biometric/sidebar.py`; take the `app` part in
  `base/tests/test_demo_date_windows.py`. Name the crumbs `cgw` → Gateways and
  `board` → Lift in `horilla_crumbs/context_processors.py`.

## Phase 6: User Story 4 - See who used the lift (P2)

**Goal**: lift-open results and board logs are stored once and listed with names and
reasons.

**Independent test**: simulated `LiftOpen` and `LiftLog` events appear once, readable
and filterable.

### Tests for User Story 4 (write first)

- [X] T036 [P] [US4] Write `biometric/tests/test_cgw_history.py`:
  - **`LiftOpen`**: stored with the employee (through the FID child mapping), the
    floors and `Reason`.
  - **`LiftLog`**: stored with the alarm code, and floors from `doorIdInfo`.
  - A duplicate `TransID` is ACKed and stored once.
  - An unapproved board → no ACK.
  - **The history view** filters by date, employee, floor and result, and shows
    readable reasons and alarms.
  - It needs `view`.

### Implementation for User Story 4

- [X] T037 [US4] Add the `LiftOpen` and `LiftLog` handlers to
  `biometric/cgw/events.py`:
  - parse the repeated `FloorsOpened` and `lockStatus`;
  - `time` comes from `Time` / `passTime` in local time;
  - store `raw`;
  - ACK after storing.
- [X] T038 [US4] Add the history view and template
  (`biometric/cgw_views.py`, `biometric/templates/biometric/cgw/history.html`), with
  the readable-text maps from contracts/ui.md, filters, and pagination.
- [X] T039 [US4] Make T036 pass.
- [X] T053 [US4] Owner feedback 2026-12-07: lift history belongs to its lift
  controller, not the menu. One page per board at `/biometric/cgw/board/<pk>/history/`
  (`cgw-board-history`), linked from the Lift controller row of the gateway page and
  from the board page; no Devices menu item and no all-lifts list.

---

### Owner update 2026-12-07: actions are buttons

- [X] T054 Owner request ("text links are not friendly"): every action on the Devices
  pages is a visible button. Add the `{% btn kind size %}` tag
  (`biometric/templatetags/device_ui.py`, theme tokens only) with a test
  (`biometric/tests/test_device_ui.py`), and use it in `cgw/gateway.html`,
  `cgw/_child_actions.html`, `cgw/board.html`, `cgw/history.html`,
  `ebkn/terminal_actions.html`, `ebkn/card_details.html`,
  `ebkn/terminal_employees.html` and `actions_html.html` (other device types).

---

## Phase 7: User Story 5 - Watch and control the gateway (P3)

**Goal**: status, alerts, refresh, lift settings and restart, all recorded.

**Independent test**: a simulated status and alert show. Refresh, a settings change and
a restart each show the gateway's answer and are recorded.

### Tests for User Story 5 (write first)

- [X] T040 [P] [US5] Write `biometric/tests/test_cgw_control.py`:
  - **`GwAlert`**: stored once, listed open, and closed by Acknowledge (who and when).
  - **`GetGwStatus`** updates the status.
  - **`SetGwConfig`**:
    - sends only the changed fields;
    - validates the trigger, mode, GPIOs (not 33–37) and actions;
    - shows `Result` and `Reason`.
  - **`RebootGw`** needs a confirmation POST.
  - **When offline**, the command fails with a clear message.
  - Every action creates a `CgwCommand` with `requested_by`.
  - No firmware-upgrade action exists.

### Implementation for User Story 5

- [X] T041 [US5] Add the `GwAlert` handler in `biometric/cgw/events.py`.
- [X] T042 [US5] Write the `CgwCommand` runner in `biometric/cgw/commands.py`, as a
  poll hook: claim queued commands for connected, approved gateways; send
  `GetGwStatus`, `SetGwConfig` or `RebootGw` on the gateway socket; record the result;
  fail commands left queued offline after 2 minutes.
- [X] T043 [US5] Add the gateway page sections:
  - status tiles, the alerts list with Acknowledge, and the actions (refresh,
    settings, restart with confirmation);
  - `GwConfigForm` in `biometric/access_forms.py`, and the views in
    `biometric/cgw_views.py`;
  - `biometric/templates/biometric/cgw/gateway.html`.
- [X] T044 [US5] Make T040 pass.

---

## Phase 8: Polish & Cross-Cutting

- [X] T045 Add the management command
  `biometric/management/commands/cgw_simulate.py`, which wraps the simulator. Run the
  quickstart §3 demo against the running stack with test serials `CGW-00000000F001`,
  `FHUI-FID-1` and `LIFT-00000000000FF001`. Record the result in `live-check.md`, then
  delete the test gateway, its devices, the floors and the level.
- [X] T046 Run the gates: ruff, then Black and isort on the touched files only.
- [X] T047 Run the `biometric`, `employee`, `attendance` and `base` suites, and
  `manage.py check` with the owner's `HORILLA_DISABLED_APPS`. Click through the new
  pages in BrowserOS as admin and as a view-only user.
- [X] T048 Add a CHANGELOG `## [Unreleased]` → `### Added` entry: the Canopi Gateway
  (FaceID and lift through one connection), floors in access levels, lift history,
  and gateway monitoring. Upgrade steps: `migrate`, add nginx `location /cgw/`,
  restart `ebkn`.
- [ ] T049 Live check with the hardware (owner present; needs gateway firmware T10,
  T12 and T13), following quickstart §4. Record it in `live-check.md`.
- [X] T050 Commit on `005-cgw-lift-gateway` only when the owner asks, as
  `[ADD] BIOMETRIC: Connect Canopi Gateways with FaceID and lift floor control`. Push
  and open the PR to `develops` only when asked.

---

## Phase 9: Contract re-read 2026-12-09 (gateway doc v1.0, firmware done)

The gateway document was re-read on 2026-12-08 after T9/T10/T12/T13/T16. The message
set is still v1.0; the differences are the TLS/CA note, the implementation appendix, and
four gaps this implementation left against the same contract (spec.md "Update
2026-12-09"). **T049 is no longer blocked by missing firmware.**

- [ ] T055 [P] Write `biometric/tests/test_cgw_board_read.py` first:
  - the board page shows **Refresh board info** and **Read entries** to managers only;
  - a POST queues one read and records who asked;
  - the runner sends `getDeviceInfo`, `getConfig` and `getLogCount` for a refresh;
  - `Read entries` pages `getUserPower` from `index=0` until `message=complete`;
  - the page shows the board's fields and compares its entries with the app's people,
    marking entries that differ or are missing on either side;
  - a refusal keeps the gateway's `GwResult`/`Reason`;
  - an offline board gets a clear message;
  - reads never send `setUserPower`, `setConfig`, `setPassword`, `setLogCallBack`,
    `resetDevice` or `deleteAll*`.
- [ ] T056 [US3] Implement the board reads:
  - `LiftBoard` gets `board_info` JSON + `board_info_at` and `board_entries` JSON +
    `entries_at`; migration `biometric 0010_lift_board_reads`;
  - `CgwCommand` gains the kinds `read_board` and `read_entries` (choices migration);
  - runners in `biometric/cgw/commands.py`, one request at a time on the board's lock;
  - views, routes and buttons in `biometric/cgw_views.py` and
    `templates/biometric/cgw/board.html`, recorded with `requested_by`.
- [ ] T057 [US5] Complete the status and device-report fields:
  - add the free-PSRAM figure (`PsramFree`) to the status tiles;
  - store `ChildStatus.Reason` on the child (`state_reason` where it fits) and show it
    beside the online/offline pill;
  - test in `test_cgw_control.py` and `test_cgw_routing.py`.
- [ ] T058 [US1] Route a frame with no `DeviceSerialNo` as contract §2.2 does: a lift
  API answer to the board with a request outstanding, a gateway answer to the gateway,
  otherwise the child with a request outstanding; never guess from the payload. Test in
  `test_cgw_routing.py` (gateway `GetGwStatus`, lift `setUserPower`, child `GetTime`).
- [ ] T059 Run T055–T058 green, then the gates (ruff, Black, isort), the `biometric`
  suite, and record the result in `live-check.md`.

## Dependencies & Execution Order

- **Setup (T001–T002)** → **Foundational (T003–T007)** → the stories.
- **US1 (T008–T019)** comes first: the session, routing and approvals.
- **US2 (T020–T023)** depends on US1. It is the second half of the MVP (attendance).
- **US3 (T024–T035)** depends on US1 (board trust) and US2 (FID user IDs).
- **US4 (T036–T039)** depends on US1. It uses names from US2/US3 when present.
- **US5 (T040–T044)** depends on US1.
- **Polish (T045–T050)** comes last. T049 no longer waits for the gateway firmware:
  T10/T12/T13 are in place (2026-12-08); it still needs the owner and the hardware.
- **Contract re-read (T055–T059)** follows the implementation; T055 ∥ T057 ∥ T058,
  T056 after T055, T059 last.

### Parallel opportunities

- T005 ∥ T006 ∥ T007.
- **US1 tests**: T008 ∥ T009 ∥ T010. T018 (nginx) at any time.
- **US3 tests**: T024 ∥ T025 ∥ T026 ∥ T027.
- **After US2**: US4 and US5 can proceed beside US3. They touch different handlers and
  templates, except `events.py` and `cgw_views.py`; do those sequentially.

## Implementation Strategy

1. **MVP = US1 + US2**: gateways connect, are approved, and attendance flows through
   them as with direct terminals.
2. **US3** adds floors; **US4** adds history; **US5** adds monitoring and control.
3. Each story ends with its tests green.
4. The simulated gateway demo (T045) comes before the hardware live check (T049).
