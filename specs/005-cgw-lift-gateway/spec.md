# Feature Specification: Canopi Gateway — FaceID and Lift Through One Connection

**Feature Branch**: `005-cgw-lift-gateway`

**Created**: 2026-12-07

**Status**: Draft — contract v1.0 confirmed; gateway firmware T9/T10/T12/T13/T16 done
(2026-12-08)

**Input**: User description: "Integrate the Canopi Gateway (CGW) according to the
frozen API contract v1.0 (`../canopi-timekeeper-gw/docs/integration-nano-hr-soft.md`,
2026-12-07)." The owner's decisions are recorded under Clarifications.

## Context

A building lobby has three devices, linked by one small gateway box (CGW):

- a **FaceID terminal** (the EBKN FID from 002);
- a **lift controller board**, which decides which floor buttons work for whom;
- the **gateway** itself.

**How the devices work together**:

- When the FaceID terminal recognises someone, the gateway tells the lift board.
- The lift board then enables only the floors that person may visit.
- Without the cloud, recognition and lifts keep working locally.

**What this feature adds**: today the app talks to FaceID terminals directly (002) and
controls when they let people through (004). With the gateway:

- the app reaches the FaceID terminal **and** the lift board through **one** connection
  that the gateway opens;
- the app approves each device;
- the app manages who may use which floors, and shows lift history and the gateway's
  health.

**The contract governs.** The message contract is version 1.0, fixed with the gateway
team on 2026-12-07. Anything that differs from it needs a new contract version on both
sides.

## Clarifications

### Session 2026-12-07 (owner, before the spec)

- Q: What is in the first version? → A: **All four parts**:
  1. attendance through the gateway;
  2. lift floor permissions;
  3. lift history;
  4. gateway monitoring and control.

  Remote firmware upgrade of the gateway is deferred: its alert codes are not fixed in
  the contract yet.
- Q: How are lift floors given to people? → A: **By extending the access levels of
  004.**
  - A level may also include floors of a lift.
  - A person's floors are the union of the floors of all their levels.
- Q: Where are gateways managed? → A: **On a separate "Gateways" page** that lists
  gateways and their devices. It sits in a new top-level **Devices** menu, together
  with Biometric Devices (see the 2026-12-07 update below). The FaceID terminal
  behind a gateway also appears in Biometric Devices, for attendance, and uses the
  same screens as other FaceID terminals.
- Q: How are floors shown? → A: **Each lift has named floors**, for example
  "1 = Lobby", "5 = Floor 4 – Accounting". The lobby floor is marked.


### Update 2026-12-07 (owner): one Devices menu

- Q: Where do the device screens live in the left bar? → A: **In a new top-level
  "Devices" menu**, right after Attendance, holding **Biometric Devices** and
  **Gateways**. Biometric Devices leaves the Attendance menu (no duplicate link).
  Access Control keeps only the rules: Schedules, Access levels, Validity dates.
  URLs do not change.

### Update 2026-12-09 (gateway team): contract v1.0 confirmed, firmware done

The gateway repository's `docs/integration-nano-hr-soft.md` was re-read on 2026-12-08
(after gateway tasks T9, T10, T12, T13 and T16). Its message set, fields and ACK rules
are **unchanged v1.0**; nothing on the Nano side needs a new contract version.

What the review changed:

- **TLS uplink**: the gateway verifies the server certificate; the server's CA bundle
  or a private CA is entered as PEM on the gateway portal (step 2), and the firmware
  waits up to 60 s for SNTP before opening `wss://`. This is gateway-side; Nano keeps
  serving `/cgw/` behind nginx with the `Upgrade` headers (FR-001). Nano MUST NOT
  require the gateway to skip certificate checks.
- **Firmware status**: `LiftLog` and lift-board online reports (T10), `LiftOpen`
  (T12), full `GetGwStatus`, `SetGwConfig` and `RebootGw` (T13) now exist on the
  gateway. `FirmwareUpgradeHttp` exists but answers `Fail`/`NotImplemented` (T17 is
  still open), so the app still MUST NOT offer firmware upgrade (FR-018).
- **Assumption retired**: "a simulated gateway is used while the firmware is
  unfinished" no longer applies to the four stories; hardware checks can follow
  `quickstart.md` §4.
- **Gaps found in the Nano implementation against the same doc** (recorded as tasks,
  not as contract changes):
  - the lift board page's promised **Refresh board info** and **Read entries**
    actions (`contracts/ui.md`) have no screen or route yet;
  - the status tiles omit the gateway's free-PSRAM figure that `GwStatus` sends;
  - `ChildStatus` may carry an optional `Reason` (`timeout`, `disconnected`); the
    app ignores it and shows only online/offline;
  - a frame with no `DeviceSerialNo` is routed by command name by the gateway
    (contract §2.2), so Nano should apply the same default for responses it
    receives.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Connect and approve a gateway and its devices (Priority: P1)

An installer mounts the gateway, points it at the company's server address and powers
it on. In the app, the administrator opens **Access Control → Gateways**:

- the new gateway is waiting for approval, and is approved;
- the FaceID terminal and the lift board behind it then appear, each waiting for its
  own approval, and are approved one by one.

From then on the page shows, for each of the three devices:

- online or offline;
- last seen;
- firmware;
- any alerts.

**Why this priority**: nothing else works until the gateway and its devices are
trusted. Separate approval keeps an unknown device from feeding data or receiving
commands.

**Independent Test**: start a simulated gateway with one FaceID terminal and one lift
board.

1. Approve the gateway, then each device.
2. Check that each device's status and last-seen time update.
3. Check that a device's data is accepted only after that device is approved.

**Acceptance Scenarios**:

1. **Given** a gateway that is not yet known, **When** it connects for the first time,
   **Then** it is recorded as waiting for approval and receives nothing else until an
   administrator approves it.
2. **Given** an approved gateway reconnecting with its credential, **When** it logs
   in, **Then** it is accepted without a new approval.
   - A gateway that registers again goes back to waiting, as a FaceID terminal does in
     002.
   - A blocked gateway is refused.
3. **Given** an approved gateway reports a device the app has not seen, **When** the
   report arrives, **Then** the device is listed under that gateway as waiting for
   approval, with its kind (FaceID or lift), serial and firmware.
4. **Given** a device waiting for approval, **When** it sends attendance or lift data,
   **Then** the app does not accept it. The gateway keeps it and delivers it after
   approval.
   - Status reports and alerts are always accepted, even from devices waiting for
     approval.
5. **Given** a device stops responding, **When** the gateway reports it offline,
   **Then** the page shows it offline with the time it was last seen.
6. **Given** the same gateway opens a second connection, **When** that happens,
   **Then** the newest connection is used and the older one is closed.

---

### User Story 2 - Attendance and access through the gateway (Priority: P1)

The FaceID terminal behind the gateway behaves for HR exactly like a FaceID terminal
connected directly:

- employees and their face photos are sent to it;
- each recognition becomes attendance;
- the access schedules, levels and validity dates of 004 apply to it.

**Why this priority**: attendance is the first reason the company has the terminal.
It must not get worse because a gateway sits in between.

**Independent Test**: through a simulated gateway:

1. Enrol an employee on the FaceID terminal.
2. Send a recognition; it becomes attendance.
3. Send it again; nothing is counted twice.
4. Cut the connection, queue three recognitions on the gateway, reconnect: all three
   arrive, in order, once each.

**Acceptance Scenarios**:

1. **Given** an approved FaceID terminal behind a gateway, **When** HR enrols an
   employee or changes their face photo, access level or validity dates, **Then** the
   change reaches that terminal through the gateway, as it does for a terminal
   connected directly.
2. **Given** a recognition from that terminal, **When** it arrives, **Then** it is
   stored, acknowledged and applied to attendance with the existing rules. A refused
   (out-of-hours) attempt never becomes attendance.
3. **Given** the same recognition arrives twice, **When** the second copy is processed,
   **Then** it is acknowledged again and counted once.
4. **Given** the gateway was offline and buffered recognitions, **When** it reconnects,
   **Then** they arrive in their original order and each is counted once.
5. **Given** the terminal behind the gateway is offline, **When** the app sends it a
   change, **Then** the gateway answers that the device is offline, and the change
   stays queued until it is back.

---

### User Story 3 - Give people the floors they may use (Priority: P2)

The security officer declares the floors of the lift, for example "1 = Lobby",
"5 = Floor 4 – Accounting", "7 = Floor 6 – Management". The officer then adds floors
to access levels, for example "Accounting staff: floors 1 and 5". The lift then lets
each person reach only the floors of their levels.

**Why this priority**: floor control is the reason for the lift board. It builds on
the trusted devices (US1) and the employee IDs on the terminal (US2).

**Independent Test**: through a simulated gateway:

1. Give a level floors 1 and 5, and assign it to one employee.
2. Check that the lift receives that employee with exactly floors 1 and 5, valid for
   their validity dates.
3. Remove the level, and check that the lift is told to remove the employee.

**Acceptance Scenarios**:

1. **Given** a lift board, **When** the officer edits its floors, **Then** each floor
   used has a number from 1 to 64, a name, and an optional "lobby" mark.
2. **Given** an access level, **When** the officer adds floors of a lift to it,
   **Then** every employee the level covers may use those floors, from the next push
   on.
3. **Given** an employee covered by several levels, **When** their floors are
   computed, **Then** the result is the union of the floors of all their levels.
   - Floors do not change with the time of day.
   - Time-of-day limits stay on the FaceID terminal, which refuses out-of-hours
     faces.
4. **Given** an employee's floors or validity dates change, **When** the change is
   saved, **Then** the lift receives that employee's full new entry:
   - their ID on the FaceID terminal as the lift key;
   - "always allowed" for the time-of-day part;
   - unlimited passes;
   - their floors;
   - their validity window, rounded to whole hours.
5. **Given** an employee loses all their floors, is deactivated, or is removed from
   the terminal, **When** the change is saved, **Then** the lift is told to remove
   that employee.
6. **Given** sending the face photo to the FaceID terminal fails, **When** floors are
   pushed, **Then** the floors still reach the lift. Face enrolment and floor
   permission are independent.
7. **Given** the lift rejects an entry, or is offline, **When** the result arrives,
   **Then** the officer sees which employee failed and why, and the entry stays queued
   for retry.

---

### User Story 4 - See who used the lift (Priority: P2)

A manager asks who went to floor 6 last night. The officer opens the lift history and
filters by floor and date. Each entry shows:

- who it was;
- when;
- which floors opened;
- whether it succeeded, and if not, why (for example "multiple floors in direct mode",
  "expired", "outside schedule", "no reply from the board").

Board alarms (unknown card, fire alarm, general alarm) are also listed.

**Why this priority**: history is needed for investigations and to fix wrong
permissions. It depends on US1–US3.

**Independent Test**: from a simulated gateway, send lift-open results and board logs.
They appear in the history with employee names, floor names, results and reasons, and
can be filtered.

**Acceptance Scenarios**:

1. **Given** a lift-open result from the gateway, **When** it arrives, **Then** the
   history shows:
   - the employee, matched by their terminal ID;
   - the time;
   - the trigger (face via the reader wire, or a remote open);
   - the floors opened, by name;
   - the result (OK / Denied / Unknown / Fail) with a readable reason.
2. **Given** a raw board log, **When** it arrives, **Then** it is stored and shown,
   with alarms highlighted: unknown card, fire alarm, general alarm.
3. **Given** the history, **When** the officer filters by date range, employee, floor
   or result, **Then** only matching entries show.
4. **Given** the same event arrives twice, **When** it is processed, **Then** it
   appears once.

---

### User Story 5 - Watch and control the gateway (Priority: P3)

The administrator checks the gateway's health on its page:

- network, signal and memory;
- the number of messages still to send;
- clock synchronisation;
- the lift trigger mode and lift mode;
- whether its devices are online.

Alerts are shown, such as a lift board password mismatch or the gateway's copy of
permissions differing from the board. The administrator can refresh the status, change
the gateway's lift settings, and restart the gateway.

**Why this priority**: it lets the company run the gateway without visiting the site.
It is not needed for daily attendance or lifts.

**Independent Test**: from a simulated gateway:

1. Send a status report and an alert.
2. Request a fresh status, change the lift mode, and restart.
3. Check that each action shows the gateway's answer and is recorded with who did it.

**Acceptance Scenarios**:

1. **Given** periodic status reports, **When** they arrive, **Then** the gateway page
   shows the latest values and when they were reported.
2. **Given** an alert, **When** it arrives, **Then** it is listed on the gateway page
   with its code, a readable meaning, its detail and its time. It stays until an
   administrator acknowledges it.
3. **Given** an online gateway, **When** an administrator asks for a fresh status,
   **Then** the page shows the gateway's answer.
4. **Given** an online gateway, **When** an administrator changes the lift settings,
   **Then** only the changed settings are sent, and the gateway's acceptance or
   refusal (with reason) is shown. The settings are:
   - the lift trigger (reader wire, or remote open);
   - the lift mode (enable, or direct);
   - the reader wire pins;
   - the allowed recognition types.
5. **Given** an online gateway, **When** an administrator restarts it, **Then** the
   app asks for confirmation, sends the restart, and the gateway reconnects by itself.
6. **Given** any of these actions, **When** it is done, **Then** it is recorded with
   who did it and when.

---

### Edge Cases

- **Unapproved device data.** Data is not acknowledged, so the gateway keeps it. After
  approval it arrives in order. Nothing is lost and nothing is invented.
- **Duplicates and replays** are always acknowledged and never counted twice.
- **Old terminal events without a sequence number** are recognised by the terminal's
  own log number.
- **A device moves to another gateway.** It keeps its identity and approval. It is
  shown under the gateway that last reported it.
- **ID limits.** An employee's terminal ID must be a number up to 99,999,999, because
  it is also the lift key. Up to 5,000 people per gateway.
- **Direct lift mode** opens nothing when a person has more than one floor besides the
  lobby. The history shows "multiple floors". The floor screens warn about levels that
  give someone several non-lobby floors on a direct-mode lift.
- **No holidays.** The FaceID terminal has no holiday model, so holidays do not change
  floors or hours.
- **No fail-open.** Losing the board or the terminal never opens floors. Manual and
  fire-alarm controls of the board keep working.
- **Board password problems** come as gateway alerts. The app never sends or stores
  the board password.
- **Commands the app must never send**: changing the board password, changing the
  board's log callback, wiping the board. The app does not offer them.
- **Unknown fields or commands** answered by the gateway are shown as failures with
  the gateway's reason, never guessed around.
- **Missing routing tag.** A response without `DeviceSerialNo` belongs to the request
  that is outstanding on that socket; the app uses the command name and the contract's
  default routing, never a guess from the payload.
- **Device reason.** A gateway device report may say why a device is offline
  (`timeout`, `disconnected`); that reason is shown beside the offline state.
- **Large messages**: the app does not depend on photos coming through the gateway.

## Requirements *(mandatory)*

### Functional Requirements

**Connection and trust**

- **FR-001**: The system MUST accept gateway connections on a dedicated address. A
  gateway registers, logs in and keeps alive like a FaceID terminal, with one
  credential per gateway serial.
- **FR-002**: Gateways MUST be approved before use, and MUST be blockable and
  unblockable.
  - A gateway that registers again goes back to waiting.
  - Unknown serials are listed for the administrator to add.
  - Only the newest connection of a gateway is kept.
- **FR-003**: Each device behind a gateway MUST be approved separately before its data
  is accepted or commands are sent to it. Devices are discovered from the gateway's
  device reports.
- **FR-004**: Every message MUST be attributed to the device it names, not to the
  gateway that carried it.

**Delivery guarantees**

- **FR-005**: Every event MUST be acknowledged only after it is stored.
  - Duplicates are acknowledged again but stored once.
  - Status reports and alerts are acknowledged even from unapproved devices.
  - Data from unapproved devices is not acknowledged.
- **FR-006**: Duplicate detection MUST use the device and its sequence number. Terminal
  recognitions MUST also be matched by the terminal's log number, including old events
  that have no sequence number.
- **FR-007**: The system MUST send at most one command at a time to each device. It
  MUST match each answer to its command by command name and device. A command with no
  answer within the contract's time limit fails and stays queued for retry.

**Attendance through the gateway**

- **FR-008**: A FaceID terminal behind a gateway MUST support everything a directly
  connected FaceID terminal supports in 002 and 004:
  - employee and face enrolment;
  - recognitions becoming attendance;
  - fetching missed logs;
  - the clock and time zone;
  - access schedules, levels and validity dates.

  Changes queued for an offline device are delivered when it is back.

**Lift floors**

- **FR-009**: Authorised users MUST be able to declare the floors of each lift board:
  numbers 1–64, a name each, and a lobby mark.
- **FR-010**: Access levels MUST be able to include floors of one or more lift boards,
  in addition to their terminals and schedule. Floor assignment uses the same targets
  as 004: employee, department and company.
- **FR-011**: For each employee and lift board, the system MUST compute the floors as
  the union over every level covering the employee, and push a full entry to the
  board:
  - the employee's FaceID terminal user ID as the key;
  - "always allowed" time;
  - unlimited passes;
  - the floors;
  - the 004 validity window, rounded to whole hours.
- **FR-012**: The system MUST remove an employee's entry from a board when they have no
  floors left on it, are deactivated, or leave the FaceID terminal of that gateway.
- **FR-013**: Floor pushes MUST NOT wait for or depend on face enrolment. Each push's
  result is shown per employee and board, and failed pushes stay queued for retry.
- **FR-014**: The system MUST NOT send the board password, change it, change the
  board's log callback, or wipe the board.

**Lift history**

- **FR-015**: The system MUST store and show lift-open results (who, when, trigger,
  floors, result, reason) and raw board logs (with alarm kinds). It MUST show employee
  and floor names, and filter by date, employee, floor and result.

**Gateway monitoring and control**

- **FR-016**: The system MUST show each gateway's latest status — network, signal,
  lowest free heap, free PSRAM, queue depth, TLS, clock, mirror size, time model,
  lift trigger/mode and device online states — with the time it was reported, and its
  devices' online states and last-seen times. A device report that carries a reason
  (for example `timeout` or `disconnected`) MUST show that reason with the device's
  state. It MUST list gateway alerts with readable meanings until an administrator
  acknowledges them.
- **FR-017**: Authorised users MUST be able to:
  - request a fresh gateway status;
  - change the gateway's lift settings, sending only changed fields and showing the
    gateway's answer;
  - restart the gateway after confirmation.

  Each action is recorded with who did it and when.
- **FR-018**: Remote firmware upgrade MUST NOT be offered in this version.

**Screens, permissions and audit**

- **FR-019**: A **Gateways** page MUST list gateways and their devices, with approval
  actions, status, last seen, firmware and alerts. It MUST sit in a top-level
  **Devices** menu, next to Biometric Devices, which moves there from the Attendance
  menu; the Devices menu MUST show to anyone allowed to see either page. The
  FaceID terminal behind a gateway MUST also appear among the biometric devices for
  attendance.
- **FR-020**: Managing gateways, devices, floors and lift settings MUST need the
  access-control permission of 004, or device-management rights. Viewing lift history
  MUST need at least the right to view biometric devices.
- **FR-021**: The lift board page MUST let an authorised user ask the board for its
  current device information, configuration and log counts (**Refresh board info**) and
  read the entries currently on the board (**Read entries**), so the board can be
  compared with the app. Both are read-only requests; they never change the board, and
  their answers are shown with the board's own result and reason.
- **FR-022**: A request Nano receives without a `DeviceSerialNo` MUST be routed the way
  the contract routes it: to the gateway for gateway commands, to the lift board for
  lift APIs, and otherwise to the device whose request is outstanding — never guessed
  from the payload.

### Key Entities

- **Gateway**: a gateway box, identified by its serial. It has:
  - an approval state and a credential;
  - its connection status and last seen;
  - its latest status report and its alerts.
- **Gateway device**: a FaceID terminal or a lift board behind a gateway. It has:
  - its own serial and kind;
  - its own approval state;
  - online/offline, last seen and firmware.

  A FaceID terminal device is also an attendance terminal as in 002.
- **Lift floor**: one floor of a lift board, with its number (1–64), name and lobby
  mark.
- **Floor grant**: on an access level, the floors of a lift board the level gives.
- **Lift entry state**: per employee and lift board, the floors and validity window
  last accepted by the board, plus the pending or failed push with its reason.
- **Lift event**: a lift-open result or a raw board log, with its time, employee,
  floors, result or alarm, and reason.
- **Gateway alert**: a code, a detail, a time, and who acknowledged it.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An installer and an administrator can bring a new gateway and its two
  devices to "approved and online" in under 10 minutes, without technical help.
- **SC-002**: With a simulated gateway:
  - 100% of recognitions sent are counted exactly once in attendance;
  - this includes duplicates and replays after a 24-hour disconnection;
  - replayed recognitions keep their original order.
- **SC-003**: A floor change made in the app reaches an online lift board within 1
  minute. 100% of employees on a board hold exactly the floors of the union of their
  levels.
- **SC-004**: An employee who leaves, or loses all their floors, is removed from the
  lift board within 1 minute when it is online. When it is not online, they are
  removed within 1 minute of it coming back.
- **SC-005**: Every lift-open result and board alarm sent by the gateway appears in the
  lift history once, with the employee's and floors' names where known.
- **SC-006**: Every gateway alert appears on the gateway page within 1 minute of
  arrival. Every control action shows the gateway's answer, or a clear "offline" or
  "no answer".
- **SC-007**: Directly connected FaceID terminals (002) keep working unchanged:
  - their existing tests still pass;
  - the live terminal keeps recording attendance.

## Assumptions

- **Topology**: one gateway serves one FaceID terminal and one lift board (type 61),
  with up to 5,000 people.
- **The contract governs**: the gateway follows contract v1.0, which is unchanged
  since 2026-12-07. Gateway firmware for the four stories is in place as of
  2026-12-08: `LiftLog` and lift online reports (T10), `LiftOpen` (T12), full
  `GetGwStatus`, `SetGwConfig` and `RebootGw` (T13), and the portal/TLS uplink (T16).
  `FirmwareUpgradeHttp` is still not implemented (T17) and stays out of the app.
  The simulator and the scripted socket remain the automated test path; the real
  FaceID terminal HT2025010001 and the real board are used for the final live check
  in `quickstart.md` §4.
- **Access model**: time-of-day limits stay on the FaceID terminal (004). The lift
  board grants floors and validity dates only, so floors do not change with the time
  of day, and there are no holidays.
- **Access schedules and shifts stay separate**, as decided in 004.
- **Messages from directly connected terminals (002)** are unchanged. The gateway uses
  its own address.
- **Firmware upgrade**, a holiday model for lifts, and per-floor schedules are out of
  scope.
