# Feature Specification: EBKN FaceID Terminal Integration

**Feature Branch**: `002-ebkn-faceid`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Integrate EBKN FaceID attendance terminals (FID M50/F500
family, 'WebSocket SDK Protocol': XML over WebSocket where the terminal is the client
and connects to the server) directly into the app's existing Biometric module as a new
device type 'EBKN FaceID', managed alongside ZKTeco/Anviz/COSEC/Dahua/e-Time Office.
The first version covers four things:

1. receive attendance — each successful face recognition on the terminal becomes a
   check-in/check-out in the app's attendance, including logs the terminal buffered
   while offline;
2. push employees to terminals — add/update/delete employees and their face photos from
   the app to the terminal;
3. device management — register terminals, see online/offline and last-seen, sync
   terminal time, re-fetch missing logs;
4. store the face snapshot captured at each recognition with the attendance record.

Protocol references: `../canopi-timekeeper-gw/DOC/FID/WebSocket SDK Protocol.docx` and
the existing Node implementation in `../canopi-timekeeper/server` (websocket-server.js,
xml-handler.js, device-sync.js). Work happens on branch 002-ebkn-faceid."

## Context

These terminals connect *to* the server; the server does not dial them. The
administrator sets the server address in the terminal's menu. The terminal then keeps
reconnecting on its own and sends every recognition to the server as it happens.

The sibling product `canopi-timekeeper` already runs these terminals in production. Its
behaviour is the reference for this feature, including the lessons in its history:

- approving a terminal is a deliberate step;
- a re-registering terminal goes back to pending approval;
- changes for a terminal that is offline are queued;
- requests to one terminal are sent one at a time.

## Clarifications

### Session 2026-12-01

- Q: How long are recognition snapshots kept? → A: Follow this repo's existing
  retention configuration. It is an install-wide operator setting, like the existing
  scheduler-history retention, with a default of 90 days. A daily cleanup job applies
  it (FR-022, SC-008).
- Q: Which photo is pushed to terminals as the face? → A: A separate attendance face
  photo, kept apart from the profile photo (FR-019).

### Session 2026-12-02 (live terminal test)

- Q: One terminal is used for both check-in and check-out. How are the in/out
  times chosen? → A: The first recognition of the working day is the check-in
  and the last one is the check-out ("first in, last out"). Recognitions in
  between are kept as logs but do not change the times. No duplicate-scan
  suppression is needed (FR-007a).
- Q: The terminal's clock jumped back to one hour fast after a successful Sync time
  (its own NTP sync with a GMT+8 zone, most likely). Can the app set the
  terminal's time zone? → A: Add a "Time zone" action on the device card (FR-013a).
- Q: A shift assigned or corrected after the day's first recognition left late
  arrival unrecorded, or wrong. Should late arrival be re-evaluated? → A: Yes, on
  every recomputation, like early departure (FR-007b).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Face recognitions become attendance (Priority: P1)

An employee looks at an EBKN terminal at the entrance. The terminal recognises them. A
moment later their check-in (or check-out) appears in the app's attendance, exactly as
it would for any other supported terminal brand.

If the terminal lost its connection, the recognitions it stored meanwhile arrive when
it reconnects. Each one counts exactly once.

**Why this priority**: recording attendance is the reason the terminal exists. With
only this story (plus registering one terminal), the company can stop using the
separate timekeeper for attendance.

**Independent Test**:

1. Register and approve one terminal.
2. Map one employee to the user on that terminal.
3. Recognise the employee. The attendance shows a check-in at the recognition time.
4. Unplug the network, recognise again, reconnect. The second record appears once.

**Acceptance Scenarios**:

1. **Given** an approved, connected terminal and an employee mapped to the terminal's
   user, **When** the terminal recognises that user, **Then** the employee's attendance
   for that day records the event at the time the terminal reported, within 10 seconds.
2. **Given** the terminal is set to the "in" direction (or "out", or "alternate"),
   **When** a recognition arrives, **Then** it is applied as check-in, check-out, or
   alternating in/out. The direction options and behaviour are the same as for the
   existing terminal types.
3. **Given** the terminal was offline and stored recognitions, **When** it reconnects,
   **Then** every stored recognition is recorded once, in time order. A recognition the
   server already has is not recorded again.
4. **Given** a recognition for a terminal user who is not mapped to any employee,
   **When** it arrives, **Then** it is kept and listed as an unmatched log for an
   administrator to resolve, and no attendance is created.

---

### User Story 2 - Register and manage terminals (Priority: P1)

An administrator adds an EBKN terminal in Settings → Biometric devices. They enter its
serial number, a name, the company and the direction. When the terminal connects for
the first time, it appears as **waiting for approval**. Only after the administrator
approves it are its recognitions accepted.

The device list shows each terminal's status (online, offline, pending, blocked), its
last-seen time, its clock and its address. From the list the administrator can:

- set the terminal's clock to the server time;
- fetch recognitions for a date range again, to fill gaps;
- block a terminal.

**Why this priority**: no recognition is trusted until the terminal is known and
approved. Story 1 cannot work without at least the registration part of this story.

**Independent Test**:

1. Add a terminal with its serial number and point the physical terminal at the
   server. It shows "waiting for approval", and recognitions are not recorded.
2. Approve the terminal. It shows "online", and recognitions are recorded.
3. Turn the terminal off. Within 2 minutes it shows "offline" with its last-seen time.

**Acceptance Scenarios**:

1. **Given** a serial number that has not been added, **When** a terminal with that
   serial connects, **Then** it is refused, and the attempt appears in a list of unknown
   terminals that the administrator can add.
2. **Given** an added but not yet approved terminal, **When** it connects, **Then** it
   is shown as pending, and none of its recognitions become attendance until it is
   approved.
3. **Given** an approved terminal that registers again (factory reset, new credentials
   or an impostor using its serial), **When** this happens, **Then** it returns to
   pending, and the administrator is told why.
4. **Given** a blocked terminal, **When** it connects, **Then** it is refused, and
   nothing it sends is recorded.
5. **Given** an online terminal whose clock is off by more than 1 minute, **When** the
   administrator chooses "sync time", **Then** the terminal's clock matches the server
   time, within 5 seconds.
6. **Given** an online terminal, **When** the administrator fetches its recognitions for
   a date range, **Then** missing recognitions in that range are added once, and the
   result says how many were new and how many were already known.
7. **Given** the terminal list, **When** a terminal is offline, **Then** it shows
   "offline", its last-seen time and the number of changes waiting to be sent to it.

---

### User Story 3 - Push employees and faces to terminals (Priority: P2)

An HR user assigns employees to a terminal: individually, or all employees of a
department or company. The app then creates each employee on the terminal, with
their name, terminal user ID and face. HR does not need to enrol them by hand at the
device.

Changes follow automatically. When an employee is renamed, deactivated or removed from
the terminal, or their face photo changes, the terminal is updated. If the terminal is
offline, the changes wait and are sent when it comes back.

**Why this priority**: enrolling people at the device works without this story. That
makes it less critical than recording attendance, but it removes most of the manual
work for companies with many employees or several terminals.

**Independent Test**:

1. Assign three employees, each with an attendance face photo, to an online terminal. All three
   can be recognised on it without enrolling them at the device.
2. Deactivate one employee. Within 1 minute they can no longer be recognised.
3. Repeat step 2 with the terminal offline. The change is applied once the terminal
   reconnects.

**Acceptance Scenarios**:

1. **Given** an employee with an attendance face photo, assigned to an online terminal, **When**
   the assignment is saved, **Then** the employee exists on the terminal with their
   face enrolled, and the app shows the per-terminal result (synced, or the reason it
   failed).
2. **Given** a face photo the terminal cannot use (no face, poor quality, too large
   even after resizing), **When** it is pushed, **Then** the employee is still created
   on the terminal without a face, and the app shows "face not accepted" with the
   terminal's reason. The change does not retry forever.
3. **Given** an assigned employee who is deactivated, deleted or unassigned, **When**
   the change is saved, **Then** the employee is removed from that terminal.
4. **Given** a terminal that is offline when a change is saved, **When** it reconnects,
   **Then** all changes waiting for it are applied. The final state on the terminal
   matches the app, even if the same employee changed several times meanwhile.
5. **Given** a terminal that already has users enrolled by hand, **When** the
   administrator imports the terminal's users, **Then** each user is listed with a
   suggested employee match (by terminal user ID, then badge ID) to confirm. Nothing
   is overwritten without confirmation.

---

### User Story 4 - See the face snapshot of each recognition (Priority: P3)

A manager reviewing a disputed check-in opens the attendance record and sees the photo
the terminal took at that moment.

**Why this priority**: it helps resolve disputes and spot buddy-punching, but
attendance works without it.

**Independent Test**: recognise an employee on a terminal set to send snapshots, then
open that attendance entry. The snapshot taken at that moment is shown.

**Acceptance Scenarios**:

1. **Given** a terminal that sends a snapshot with each recognition, **When** the
   recognition is recorded, **Then** the snapshot is stored with it and shown on the
   attendance entry to users allowed to see that employee's attendance.
2. **Given** a user who is not allowed to see an employee's attendance, **When** they
   try to open that employee's snapshot by any route, **Then** access is refused.
3. **Given** snapshots older than the retention period, **When** the retention job
   runs, **Then** those snapshots are deleted. The attendance records stay.

---

### Edge Cases

- **Two connections with one serial**: when a terminal reconnects while its previous
  connection is still half-open, the newest proven connection wins. Requests waiting
  on the old one fail cleanly and are retried, never lost silently.
- **Duplicate deliveries**: the terminal repeats a recognition it did not see
  acknowledged. Duplicates are recognised and recorded once.
- **Wrong terminal clock**: recognitions are recorded at the terminal's reported time.
  A terminal whose clock differs from the server's by more than 5 minutes is flagged in
  the device list.
- **Clock across midnight and night shifts**: recognitions are assigned to attendance
  days by the same rules the app already uses for night shifts. The terminal type does
  not change those rules.
- **Unmapped or deleted employee**: a recognition for a terminal user who maps to no
  active employee becomes an unmatched log (User Story 1, scenario 4). It is never
  dropped silently.
- **Slow or unresponsive terminal**: a request that gets no answer within the timeout
  is marked failed and retried later. It does not block other terminals.
- **Attendance not installed**: if the Attendance app is not installed, terminals
  can still be registered and recognitions are stored as logs. No attendance is
  created, and nothing errors.
- **Invalid serial**: a serial number with characters outside the allowed set is
  refused before anything is stored or displayed.

## Requirements *(mandatory)*

### Functional Requirements

**Terminal registration and trust**

- **FR-001**: Administrators MUST be able to add an "EBKN FaceID" terminal with a
  serial number, name, company and direction (in / out / alternate / system, where
  the terminal decides / first in, last out),
  in the same device list as the other supported brands.
- **FR-002**: The system MUST accept a connection only from an added, approved, not
  blocked terminal whose credentials match the ones the system issued to that serial.
  Everything else MUST be refused, and nothing it sends may be recorded.
- **FR-003**: Connection attempts from unknown serial numbers MUST be listed, so an
  administrator can add them.
- **FR-004**: An approved terminal that registers again MUST return to pending
  approval, and the reason MUST be shown to administrators.
- **FR-005**: Administrators MUST be able to approve, block and unblock terminals. A
  blocked terminal MUST be disconnected immediately.

**Attendance capture**

- **FR-006**: Each recognition from an approved terminal MUST be stored as a terminal
  log, holding the terminal, the terminal user ID, the reported time, the verification
  type and the in/out state as reported.
- **FR-007**: Each stored log for a mapped employee MUST be applied to attendance
  through the same check-in/check-out rules and direction options as the existing
  terminal types.
- **FR-007a**: In the "first in, last out" direction, the employee's attendance
  for a working day MUST have one check-in at the earliest recognition of that day
  and one check-out at the latest, whatever order the recognitions arrive in
  (live, after an offline period, or re-fetched). A single recognition leaves the
  day checked in. Recognitions in between are kept as logs. Working days follow the
  app's existing rules, including night shifts. The option is offered for EBKN
  terminals only.
- **FR-007b**: In the "first in, last out" direction, each recomputation of a day
  MUST also re-evaluate late arrival against the shift and grace time in force at
  that moment, as early departure already is. For the current day, the attendance
  follows the employee's current shift; for an earlier day, it keeps its recorded
  shift and takes the employee's shift only if it had none. A late-arrival record
  that no longer applies is removed. Days with no new recognition are not
  revisited.
- **FR-007c**: Administrators who may change attendance MUST be able to recalculate
  first-in/last-out attendance for a date range from a terminal's card. The
  recalculation rebuilds each day from the stored logs and re-evaluates late
  arrival and early departure. Optionally it applies each employee's current shift
  to those days. The run is recorded with who did it and its counts.
- **FR-008**: The system MUST acknowledge each recognition to the terminal only after
  storing it, so the terminal re-sends anything not stored.
- **FR-009**: Repeated deliveries of the same recognition MUST NOT create a second log
  or a second attendance effect.
- **FR-010**: Logs that map to no active employee MUST be kept as unmatched and listed
  for administrators. Mapping them to an employee later MUST apply them to attendance.
- **FR-011**: Administrators MUST be able to fetch an online terminal's recognitions
  for a chosen date range. Only recognitions the system does not have are added, and
  the outcome (new / already known) is reported.

**Device status and time**

- **FR-012**: The device list MUST show, per terminal:
  - status (online / offline / pending / blocked);
  - last-seen time;
  - last known address;
  - the terminal clock and its difference from server time;
  - the number of queued changes.

  Offline MUST be shown within 2 minutes of the connection dropping, including when
  the terminal loses power without closing the connection.
- **FR-013**: Administrators MUST be able to set an online terminal's clock to server
  time.

- **FR-013a**: Administrators MUST be able to read the terminal's own network-time
  setting (NTP server and time zone) and set the terminal's time zone to the
  install's time zone from the device card, so the terminal's own time sync stops
  moving its clock away from the server. The result, or the terminal's refusal, is
  shown and recorded like the other terminal actions.

**Employees and faces on terminals**

- **FR-014**: HR users MUST be able to assign employees to a terminal individually, or
  in bulk by company or department, and remove those assignments. Each assignment has a
  terminal user ID that is unique on that terminal.
- **FR-015**: Assigning, editing (name, active state, attendance face photo), unassigning,
  deactivating or deleting an employee MUST update every terminal the employee is
  assigned to.
- **FR-016**: Changes for an offline terminal MUST be queued and applied when it
  reconnects. The end state on the terminal MUST match the app's current
  data, not each intermediate change.
- **FR-017**: Face photos MUST be prepared to the terminal's limits before sending
  (JPEG, at most 32 KB). If the terminal rejects a face, the user MUST still be created
  on the terminal, and the reason MUST be shown. A rejected face MUST NOT be retried
  without a new photo.
- **FR-018**: Administrators MUST be able to import the users already on a terminal
  and confirm a suggested employee match for each, before anything is linked or
  overwritten.
- **FR-019**: The face photo pushed to terminals MUST come from a dedicated
  **attendance face photo** on the employee record. It is held apart from the profile
  photo. Only users who manage biometric enrolment may change it; they and the
  employee themselves may view it.
  - The profile photo is never sent to terminals.
  - An employee without an attendance face photo is created on the terminal without a
    face.

**Recognition snapshots**

- **FR-020**: When a terminal sends a snapshot with a recognition, it MUST be stored
  with that log and shown on the related attendance entry.
- **FR-021**: Snapshots MUST be visible only to users permitted to view that
  employee's attendance. They MUST be served only through permission-checked access,
  never as public files.
- **FR-022**: Snapshots MUST be deleted once they are older than the snapshot
  retention period. The logs and the attendance stay.
  - The period is an install-wide setting, chosen by whoever runs the install, in the
    same way as the app's other retention settings.
  - It defaults to 90 days.
  - A daily background cleanup applies it.

**Operations**

- **FR-023**: Requests to one terminal MUST be sent one at a time. A slow or failed
  terminal MUST NOT delay any other terminal.
- **FR-024**: Every administrative action on a terminal MUST be recorded in an
  audit trail that shows who did it and when: add, approve, block, unblock, sync
  time, fetch logs, import users.
- **FR-025**: The terminal connection endpoint MUST work over an encrypted connection
  in production.

### Key Entities

- **EBKN terminal**: an EBKN FaceID terminal known to the system. It has a serial
  number, name, company, direction, approval state (pending / approved / blocked),
  issued credential, last-seen time, last address, last reported clock and connection
  status. It extends the existing biometric-device record with a new device type.
- **Terminal user mapping**: links an employee to a terminal user ID on one terminal,
  with the employee's sync state on that terminal (synced / queued / failed + reason,
  face accepted or rejected). One employee can be on several terminals.
- **Terminal log**: one recognition. It holds the terminal, terminal user ID, reported
  time, verification type, reported in/out state, the delivery identifier used to
  detect duplicates, the employee (if mapped), whether it was applied to attendance,
  and an optional snapshot.
- **Pending terminal change**: a queued "make this employee correct on this terminal"
  item, with attempt count and last error.
- **Unknown terminal attempt**: a connection from a serial that has not been added,
  with first-seen and last-seen times and the address it came from.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 99% of recognitions from an online terminal appear in the employee's
  attendance within 10 seconds.
- **SC-002**: After a terminal is offline for up to 24 hours and reconnects, 100% of
  the recognitions it stored are recorded exactly once, within 5 minutes of
  reconnection.
- **SC-003**: In a test of 100 repeated deliveries of the same recognition, 0
  duplicate attendance effects occur.
- **SC-004**: A terminal that is not approved, blocked, or presents wrong credentials
  gets 0 recognitions accepted.
- **SC-005**: An HR user can put 50 employees with attendance face photos onto a terminal in under 5
  minutes of their own time, with no enrolment at the device. At least 95% of good,
  frontal photos are accepted as faces.
- **SC-006**: Changes queued for an offline terminal are fully applied within 5
  minutes after it reconnects, with the terminal's users matching the app.
- **SC-007**: A terminal's offline status is visible within 2 minutes of disconnection.
- **SC-008**: Snapshots older than the retention period: 0 remain after the retention
  job runs.
- **SC-009**: At least 20 terminals can be connected at once without SC-001 dropping
  below its target.

## Assumptions

- **Supported terminals**: EBKN FaceID terminals of the FID M50/F500 family speak the
  "WebSocket SDK Protocol" (V-series log events with optional snapshot, user and face
  management, time get/set, log retrieval by range). The behaviour of
  `canopi-timekeeper` with these terminals in production is the reference. Terminal
  functions outside the four stories (access timezones, door control, Wi-Fi/Ethernet
  settings, firmware upgrade, remote fingerprint enrolment) are out of scope.
- **Live terminal**: at least one real terminal is available on the same network as the
  development stack for end-to-end testing.
- **Fit with the existing Biometric module**:
  - The existing module (device list, employee-to-device mapping, direction options,
    check-in/out rules) is extended, not replaced.
  - Permissions follow the module's existing permissions.
  - Attendance rules (shifts, night shifts, late/early) are unchanged.
- **Deployment**:
  - The app is reachable by the terminals: same LAN, VPN, or a public address behind
    the existing reverse proxy, with TLS in production.
  - Terminals keep reconnecting on their own, so no server-initiated discovery is
    needed.
- **Migration from `canopi-timekeeper`**: moving existing terminals and historical
  logs from `canopi-timekeeper` into the app is out of scope. Terminals can be pointed
  at the app one at a time.
- **Personal data**: face photos and snapshots are sensitive personal data.
  - Attendance face photos are visible only to users who manage biometric enrolment
    and to the employee themselves.
  - Snapshots are visible only to users who can already see the employee's attendance. Collecting employee
  consent for biometric processing is the customer's HR process, outside the app.
