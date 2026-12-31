# Research: Canopi Gateway (CGW) on Nano

**Sources**:

- **The contract**:
  `../canopi-timekeeper-gw/docs/integration-nano-hr-soft.md` v1.0 (2026-12-07). In this
  document it is "the contract"; §n refers to its sections.
- **The gateway repo**: `SPEC.md` decisions D1–D41, `docs/findings.md`, and the board
  fixtures in `test/fixtures/lift/`.
- **The 002/004 code**: `biometric/ebkn/{gateway,session,sync,commands,logs,access}.py`,
  `biometric/access.py`, `docker/nginx.conf`.

## R1. One process, one port, two paths

**Found**:

- The `ebkn` service (`run_ebkn_gateway`) serves one WebSocket port (8770). nginx
  forwards `/ebkn/` to it, and the handler does not look at the path.
- The contract leaves the choice of process to Nano and suggests a shared one (§12 #6).

**Decision**: the same process serves both paths.

- `Gateway.handler` reads the request path:
  - `/cgw/…` → `CgwSession`;
  - anything else → the existing EBKN handling, unchanged (SC-007).
- nginx gets `location /cgw/` with the same upstream and timeouts as `/ebkn/`.

**Rationale**: the CGW carries a FaceID terminal that must reuse every 002/004 path:
sync, commands, logs, access. In one process the child terminal lives in the same
`Gateway.by_terminal` map as direct terminals (R4).

**Rejected**: a second service. It would need a second copy of the terminal registry
and cross-process request routing.

## R2. Gateway identity and trust

**Decision**:

- **A new model, `CgwGateway`**, mirrors the trust fields of `EbknTerminal`:
  - `serial` `CGW-<12 hex>`, `state` (pending, approved or blocked), `token_hash`;
  - `connected`, `last_seen`, `last_ip`, `company_id`;
  - the latest status report and its time.
- **A small `biometric/cgw/session.py`** applies the 002 rules to it:
  - Register issues a token, or returns a re-registering gateway to pending;
  - Login gives `OK`, `FailUnknownToken` or `FailAccessDenied`;
  - KeepAlive answers with `ServerTime`;
  - the newest connection wins.
- **Unknown serials** reuse `EbknUnknownAttempt` with `terminal_type = "CGW"`, so they
  appear on the Gateways page with an **Add** action.

**Rationale**: a gateway is not an attendance device, so it must not appear in
Biometric Devices. An `EbknTerminal` is one-to-one with a `BiometricDevices` row and
would. The session rules are about 80 lines, and the tests copy the 002 session
tests.

## R3. Child devices

**Decision**:

- **The FaceID child is an `EbknTerminal`.**
  - It gets a new nullable FK `gateway` → `CgwGateway`, and its own `BiometricDevices`
    row of type `ebkn`, in the gateway's company. It therefore shows in Biometric
    Devices and uses every 002/004 screen (FR-008, FR-019).
  - The first `ChildStatus` for an unknown FaceID serial creates both rows, `pending`.
  - Approval sets the terminal `approved`, from the Gateways page or the device card.
- **The lift child is a new `LiftBoard`**, a `HorillaModel`, with:
  - `gateway`, `serial` `LIFT-<deviceKey>`, `device_key`, `state`;
  - `online`, `last_seen`, `firmware`, `company_id`.

  It is created `pending` on its first `ChildStatus`.
- **When a device moves to another gateway**, a `ChildStatus` from that gateway moves
  its FK. The device keeps its state (spec Edge Cases).

## R4. A FaceID terminal behind a gateway reuses 002 unchanged

**Found**: every 002/004 path talks to a terminal through
`gateway.by_terminal[terminal_id]`. That is a `Connection` with `send()`, `inflight`
(one request at a time), `trusted` and `lock`.

**Decision**: a **`ChildConnection`** (a `Connection` subclass) is registered in
`by_terminal` for the FaceID child.

- **Outgoing** (`send(text)`): it inserts `<DeviceSerialNo>` and `<TerminalType>` of
  the child after `<Message>` when they are absent, then writes to the parent CGW
  socket. Requests, and the ACKs that existing handlers send, then route correctly
  (§2.2, §2.4).
- **Incoming**: `CgwSession` reads `DeviceSerialNo`.
  - **Frames for the FaceID child** go to `gateway.handle_frame(child_conn, frame)`:
    events reach `EVENT_HANDLERS` (`on_timelog` stores, ACKs and applies), and
    responses resolve `child_conn.inflight`.
  - **Frames for the CGW or the lift** are handled by `CgwSession` (R6–R8).
- **Trust**: `child_conn.trusted` = CGW trusted, **and** child approved, **and** child
  reported online. Data from an untrusted child is neither stored nor ACKed: the
  existing `handle_event` already returns early, so the CGW keeps the data (§1.4).
- **Liveness**:
  - a child has no KeepAlive on `/cgw/` (§3.1), so `session.mark_stale` skips
    terminals that have a `gateway`;
  - `CgwSession` marks the child connected or disconnected from `ChildStatus.Online`
    and from the CGW socket itself.
- **Login hooks** (`drain_on_login`, clock read) run when a child becomes trusted.
  This is the same moment `on_trusted` uses today.
- **When the FaceID child is offline**, the CGW answers a request with
  `Result=Fail, Reason=DeviceOffline|Timeout`. It arrives as a normal response, so the
  sync row records it as a failure and stays queued (US2 scenario 5).

**Rationale**: it needs no change to sync, commands, logs or access encoding.
SC-007 (002 unchanged) follows.

## R5. ACK, deduplication and order

**Decision**:

- **FaceID events** (`TimeLog_v2`, old `TimeLog` without `TransID`, `AdminLog*`) go
  through the 002 handlers.
  - Deduplication by `(terminal, LogID)` already exists in `logs.store_log`.
  - The ACK carries the `TransID` when there is one; the child connection adds
    `DeviceSerialNo` (§2.4).
- **CGW-generated events** (`ChildStatus`, `GwStatus`, `GwAlert`, `LiftLog`,
  `LiftOpen`):
  - each is stored, or applied, before the ACK `<Response>name</Response>` with
    `DeviceSerialNo`, `TransID` and `Result=OK`;
  - a store failure → `Result=Fail`, and the CGW resends (§2.4).
- **Deduplication of CGW events**:

  | Event | How a duplicate is recognised |
  |---|---|
  | `GwAlert` | unique `(gateway, trans_id)` |
  | `LiftLog`, `LiftOpen` | unique `(board, trans_id)` on `LiftEvent`. The CGW numbers its events from one increasing counter (§2.4), so `TransID` is unique per device across both kinds |
  | `ChildStatus`, `GwStatus` | idempotent: the latest wins; a replay never overwrites newer data (compare the event `Time` / `LastSeen`) |

- **Order**: the CGW resends in order until ACKed. Nano acknowledges in arrival order,
  per socket.
- **Unapproved devices**:
  - `ChildStatus`, `GwStatus` and `GwAlert` are always ACKed;
  - `LiftLog` and `LiftOpen` of an unapproved board are not ACKed, so the CGW keeps
    them (§1.4).

## R6. Lift board commands: XML ⇄ the vendor API, and one request at a time

**Found**:

- The contract maps each vendor API to XML with the same field names (§4.1–4.2).
- Arrays are repeated tags, and objects inside arrays are nested. For example
  `<powerList>…<doorPower><doorId>1</doorId></doorPower>…</powerList>` (gateway
  `SPEC.md` §3.4).
- Responses carry `GwResult`, `HttpStatus`, `Reason`, and the board's raw `result`,
  `message` and `data`.

**Decision**:

- **`biometric/cgw/liftxml.py`**:
  - `build(name, payload)` turns a dict into the request, repeating list items as
    tags, with `Empty="Yes"` for an empty list;
  - `parse_response(message)` returns `(ok, board_ok, reason, data)`.
  - Only the APIs Nano uses are built: `setUserPower`, `getUserPower`,
    `getDeviceInfo`, `getConfig`, `getLogCount`, `openDoorControl`.

  It never builds `setPassword`, `setLogCallBack`, `resetDevice`, `deleteAllUserPower`
  or `deleteAllUserManager` (FR-014).
- **The board's connection**: a `LiftConnection` (like `ChildConnection`) is
  registered per board in `Gateway.by_board`. It has its own `inflight`, so there is
  one request per board at a time (§2.4, FR-007).
- **Time limit**: 10 s (§3.2). The CGW may also answer `GwResult=Timeout` or
  `DeviceOffline` itself.

## R7. Floors: model, union and push

**Decision**:

- **`LiftFloor`**: `board`, `door_id` 1–64 (unique per board), `name`, `is_lobby`.
- **`AccessLevel.floors`**: a new M2M to `LiftFloor`, so a level may give floors of
  several boards (FR-010).
- **The floor core** extends `biometric/access.py`, vendor-neutral:
  `floors_for(employee, board)` returns the set of `door_id`s, as the union over the
  covering levels. It uses the existing `Resolver`, which gains each level's floors.
- **Who is on a board**: an employee is on a board when **both** hold:
  - they are mapped (`BiometricEmployees`) on the FaceID terminal of the **same
    gateway**;
  - they have at least one floor on that board.

  Otherwise the board must not have them (FR-012).
- **The entry** (FR-011, contract §7, D14/D15/D34):

  ```text
  opType 1, cardSN = terminal UserID (str), Name = employee name (≤ 32),
  password "", isSuper 0, passTimes 0, timeGroup 0, accNo 0, isManager 0,
  beginExpDate = valid_from 00:00:00 (or 2000-01-01 00:00:00),
  endExpDate   = (valid_to + 1 day) 00:00:00 (or 2099-12-31 23:00:00),
  doorPower    = [{doorId} …] sorted
  ```

  - The board rounds dates down to the hour (§4.2). An exclusive end at the next
    midnight keeps the person valid through the whole of `valid_to`.
  - The validity dates are the same ones 004 computes: they follow the company switch
    and the overrides.
- **Removal**: `opType 0` with `cardSN`.
- **Queue**: `LiftUserSync(board, user_id, version, attempts, last_error)` works like
  `EbknUserSync`.
  - **When rows are queued**: whenever 004 marks a (terminal, user) pair whose terminal
    has a gateway, and on any floor grant, floor or board change.
  - **The drain** runs per board, under a board `op_lock`, when the board's connection
    is trusted.
  - **State after an answer**: `LiftUserState(board, user_id, floors, begin, end,
    result, reason, synced_at)` records what the board accepted (`GwResult=OK` and
    `result=true`). Any other answer keeps the row queued with the reason (FR-013).
- **Face enrolment**: floor pushes never look at the face state (D36).
- **Limits**: up to 5,000 people per gateway (D10). A terminal user ID must be a
  number of at most 8 digits (D14); the 002 validation already enforces this.

## R8. Direct-mode warning

- **The lift mode** (`enable` or `direct`) is a gateway setting (§5.5). It is reported
  in `GwStatus.LiftMode`.
- **When the gateway is in `direct` mode**, these screens show a warning for any
  employee whose floors on that board, lobby excluded, number more than one:
  - the level form;
  - the employee access page.

  Such a person would get `LiftOpen Reason=multiple_floors` (D32). Saving is still
  allowed: it is a warning, not a limit.

## R9. Gateway status, alerts and commands

- **`GwStatus`** and the `GetGwStatus` answer are stored as a JSON blob on
  `CgwGateway.status`, with `status_at`. The page shows the contract's fields (§5.2).
- **`GwAlert`** is a model: `gateway`, `trans_id` (unique per gateway), `code`,
  `detail`, `time`, `acknowledged_by`, `acknowledged_at`. Readable meanings come from
  §5.3; an unknown code shows as itself.
- **`CgwCommand`** (like `EbknCommand`) has a gateway, a kind (`get_status`,
  `set_config`, `reboot`), args, a status, a result and `requested_by`.
  - The poll hook runs commands for connected, approved gateways.
  - `SetGwConfig` sends only the fields the user changed (§5.5). The form validates:
    - the trigger: `wiegand` or `remote_open`;
    - the mode: `enable` or `direct`;
    - the GPIOs: integers, not 33–37;
    - the actions: a subset of `FACE`, `FP` and `Card`.
  - `RebootGw` requires a confirmation.
  - `FirmwareUpgradeHttp` is not offered (FR-018).

## R10. Lift history

**Decision**: `LiftEvent` holds:

- `board`, `kind` (`open` or `log`), `trans_id` (unique per board), `time`;
- `user_id`, `employee` (resolved through the FaceID child's mapping), `floors` (a
  list of `door_id`s), `trigger`;
- `result`, `reason`, `alarm_code`, `raw` (JSON).

The list is filterable by date, employee, floor and result. Alarms show readable
names: 80 unknown card, 83 fire alarm, 95 alarm.

## R11. Simulated gateway for tests and demos

**Found**: `../canopi-timekeeper-gw/tools/sim/cgw_sim.py` simulates **Nano**: it is a
server, made to test the ESP32. Nano needs the opposite: a simulated **gateway
client**.

**Decision**: add `biometric/cgw/simulator.py`, similar to the 002 EBKN simulator. It
is an asyncio client that:

1. registers and logs in as `CGW-…`;
2. sends `ChildStatus` for one FID and one LIFT, and `GwStatus`;
3. answers FID requests with `OK`, and lift requests with
   `GwResult OK`, `result true`;
4. emits `TimeLog_v2`, `LiftOpen`, `LiftLog` and `GwAlert` on demand;
5. can buffer events and replay them, to check order and duplicates.

It serves the tests, through the scripted-socket pattern of 002, and the quickstart
before the hardware is ready.

## R12. Placement in the UI

- **Devices menu** (owner update 2026-12-07): a new top-level menu after Attendance
  with **Biometric Devices** (moved from Attendance) and **Gateways** (FR-019).
  The sidebar loader takes one menu per `SIDEBARS` entry, so an entry may now name a
  module as `app:module` (`"biometric:devices_sidebar"`); plain app names work as
  before. The Gateways submenu holds:
  - the gateway list, and each gateway's page with its devices, status, alerts and
    actions;
  - the board page, with its floors and per-employee lift sync;
  - the lift history.
- **Access level wizard (004)**: step 2 becomes "Terminals & floors", with a
  multi-select of floors grouped by board.
- **Employee access page**: a "Lift floors" block per board shows the floors, the
  validity window and the sync state.
