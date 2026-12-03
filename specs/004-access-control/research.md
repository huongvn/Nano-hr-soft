# Research: Access Control on EBKN FaceID Terminals

**Sources**:

- the EBKN "WebSocket SDK Protocol" (FID M50/F500), sections `GetUserData`,
  `SetUserData`, `GetAccessTimeZone`, `SetAccessTimeZone` and the log actions;
- the 002 code: `biometric/ebkn/sync.py`, `biometric/signals.py`,
  `biometric/ebkn/logs.py`, `biometric/models.py`;
- the ZKTeco and Hikvision documentation reviewed on 2026-12-03 (see the spec's
  Context).

## R1. How effective access becomes terminal data

**Found**:

- **Access time zones.** A terminal keeps 50 of them (`TimeZoneNo` 0–49).
  - Each zone has 7 sections, `TimeSection_0..6`, one per weekday (Sunday to
    Saturday).
  - Each section is `start, end` in minutes of the day (`hour * 60 + minute`).
  - A zone therefore holds **one window per weekday**.
- **User record.** A user carries `TimeSet1..TimeSet5`, each a zone number 0–49, plus
  `Enabled` and the date range fields `UserPeriod_Used`, `UserPeriod_Start` and
  `UserPeriod_End`. A date is encoded as `(Year-2000) << 16 + (Month << 8) + Day`.
- **Refused scans.** A refused scan is reported with action `InvalidTZ`. In 002,
  `NON_ATTENDANCE_ACTIONS` already lists `invalidtz` and `verifyfail`, so such a scan
  is stored but never applied to attendance. FR-015 holds today and only needs a
  test.
- **Gaps in the protocol.** It does not say:
  - which value of `TimeSet` means "no zone";
  - what zone 0 holds on a factory terminal;
  - whether `end` is inclusive;
  - whether 1440 is accepted.

**Decision: slot encoding.**

1. Compute the person's effective weekly windows on the terminal (R2). Merge
   overlapping and touching windows. Count the most windows on any one day: that is
   `k`, at most 5.
2. Build `k` **slot patterns**. Slot `i` holds the `i`-th window of every weekday,
   sorted by start time. A day with fewer windows gets the empty section `0, 0` in
   that slot.
3. Each slot pattern is one terminal zone. Patterns are de-duplicated per terminal by
   a hash, so 200 people on "Office hours" share one zone.
4. `TimeSet1..k` point at those zones. The remaining TimeSets point at the reserved
   **never** zone.

**Reserved zones.** Two zones are owned by the app and pushed to every terminal:

- **zone 0, "any time"**: `0, 1439` on all 7 days;
- **zone 1, "never"**: `0, 0` on all 7 days.

An **unrestricted** person gets `TimeSet1 = 0` and `TimeSet2..5 = 1`. That leaves
**48 zones** (2–49) for patterns. The spec's limit "50 per terminal" becomes 48 usable,
and FR-013 is updated to say so.

**Stable numbering.** A pattern keeps its zone number while any user on that terminal
needs it. The push order guarantees no one is briefly given the wrong access:

1. new zones are pushed before the users that need them;
2. users are pushed;
3. zones nobody uses any more are released, and their number becomes free. They are
   not rewritten to "never": no user points at them.

**To verify on the live terminal (T-live, before the user pushes are switched on)**:

- `GetAccessTimeZone 0..1`: the factory contents;
- `GetUserData` of an existing user: the default `TimeSet` and `UserPeriod` values;
- a one-window zone: scan inside it, scan outside it, and scan at the end minute
  (`InvalidTZ` expected only outside);
- whether `0, 1439` covers 23:59, and whether `0, 1440` is accepted.

If the factory zone 0 is not "any time", nothing changes: the app pushes its own zones
0 and 1 before any user is updated.

**Rejected**:

- **One zone per (person, terminal)**: only 50 people could be restricted per terminal.
- **Rewriting zones in place** when a schedule changes: people who share a zone
  number would get each other's windows for a while.
- **Using `Enabled = No` to block a person outside their hours**: the app would have
  to flip it on a timer. The terminal can enforce the windows itself.

## R2. Effective access (vendor-neutral)

**Decision**: a pure module `biometric/access.py`, with no EBKN or ORM types in its
results.

- `effective_windows(employee, device)` returns either `UNRESTRICTED` or
  `{weekday: [(start, end), …]}`, with weekday 0 = Monday.
  1. Take every active `AccessAssignment` whose target is the employee, the employee's
     current department or the employee's current company.
  2. Keep the levels whose `devices` include `device`.
  3. If none remain, the result is `UNRESTRICTED`. Otherwise it is the union, per
     weekday, of their schedules' windows, merged.
- `validity(employee)` returns `(valid_from, valid_to, source)`.
  - The source is `override`, `work_info` or `off`.
  - It is `off` when the employee's company has not switched validity on (FR-011a).
- `check_limits(changes)` validates a pending change. It recomputes the access of
  every (employee, terminal) pair the change touches. It refuses the change if a
  person needs more than 5 windows on a day, or a terminal more than 48 patterns.
  The refusal lists who or which terminal, and the limit.

The EBKN encoder (`biometric/ebkn/access.py`) turns these results into zones and
user fields (R1). A ZKTeco or Hikvision encoder would read the same results.

**Rationale**: the spec requires schedules and levels to be vendor-neutral (FR-003).
The access view (FR-016) and the limit check (FR-013) need the same computation the
encoder uses, so there is a single source of truth.

## R3. Reaching the terminals

**Found**: 002 pushes users through the `EbknUserSync` queue.

- A change marks (terminal, user ID) dirty.
- The gateway drain reads the **current** desired state, then calls `SetUserData Set`.
- The drain runs under the terminal's `op_lock`, one request at a time.
- `SetUserData Set` today sends `Enabled=Yes` and no `TimeSet` or `UserPeriod`.

**Decision**: extend that path. No second queue.

- `_plan` adds the effective access to the user plan:
  - `TimeSet1..5`, from the encoder;
  - `UserPeriod_Used`, `UserPeriod_Start` and `UserPeriod_End`, from `validity()`.
    When validity is off or both dates are open, `UserPeriod_Used=No`. An open
    side is encoded as 2000-01-01 or 2099-12-31.
- A new per-terminal table `EbknAccessZone` holds the zone numbers. Inside the drain,
  before the users:
  - zones that are missing or changed are pushed with `SetAccessTimeZone`;
  - the reserved zones 0 and 1 are pushed once per terminal, and again whenever the
    terminal reconnects without them.
- Zone allocation happens in `_plan`, under the terminal's `op_lock`. Only the drain
  allocates, so there is no race.
- **What marks users dirty** (new signal receivers):

  | Change | Users marked |
  |---|---|
  | schedule windows | every user of every level using it, on that level's terminals |
  | level schedule or terminals | the level's covered employees, on old and new terminals |
  | assignment added or removed | its covered employees, on the level's terminals |
  | `EmployeeWorkInformation`: department, company, joining date, contract end date | the employee, everywhere |
  | validity override saved or deleted | the employee, everywhere |
  | company validity switch | every enrolled employee of that company |

  A large change, such as a company-wide level, can mark thousands of rows. It is
  marked in bulk (`bulk_create` with `ignore_conflicts`, plus a version bump), in
  one transaction, not row by row.
- **Sync status (FR-014)**:
  - the terminal shows "access in sync / N waiting / failed (reason)", from the
    queue and `EbknUserState.result`;
  - zone push failures are kept on `EbknAccessZone.last_error`.

**Rejected**:

- **A separate "apply" command per terminal**: the owner chose automatic pushes.
- **Pushing access with a dedicated request**: EBKN has none. Access lives in the user
  record.

## R4. Limits check at save time (FR-013)

**Decision**: forms and views call `check_limits` inside the save transaction, before
committing.

- It recomputes the access of the affected employees and terminals from the
  in-memory change, using the same functions as R2.
- For the terminal count, it includes every pattern the terminal needs after the
  change, not only the patterns of the changed people.
- On refusal, the form shows a list, for example:
  - "Nguyễn Văn A on Main gate would need 6 windows on Monday (max 5)";
  - "Main gate would need 51 time patterns (max 48)".

  Nothing is saved.

**Rationale**: SC-004 requires 0 saved configurations over the limit. Checking at the
drain would be too late: the data would already be saved.

## R5. Validity dates and the switch-on review (FR-009–FR-011a)

**Decision**:

- **`AccessValidityOverride`** (one per employee) holds `valid_from` and `valid_to`.
  Either may be empty.
- **`AccessControlSetting`** (one per company) holds `validity_enabled`, plus who set
  it and when.
- **The switch-on page** lists the enrolled employees of the company whose effective
  dates exclude today:
  - expired, such as a past Contract End Date;
  - not yet valid, such as a future Joining Date.

  Each row has a link to edit the override. Switching on marks every enrolled
  employee of the company. Switching off sends `UserPeriod_Used=No` again.

## R6. Audit (FR-018)

**Found**:

- `HorillaModel` carries `created_by`, `modified_by` and an `AuditlogHistoryField`.
- `AUDITLOG_INCLUDE_ALL_MODELS = False`, so models are only audited when registered.

**Decision**: register the four editable models with `auditlog.register`:

- `AccessSchedule`;
- `AccessLevel`, with `m2m_fields={"devices"}`;
- `AccessAssignment`;
- `AccessValidityOverride`.

`AccessControlSetting` is registered too. Each model page shows its history, as other
Horilla records do.

## R7. Permissions and UI placement

**Decision**:

- **New permission**: `biometric.manage_access_control`, declared on `AccessLevel`.
  It is required for every write view. Viewing an employee's access needs
  `biometric.view_biometricdevices`, as for the terminal employee list in 002.
- **Sidebar**: a new **Access Control** entry under Attendance, next to Biometric
  Devices. It shows for holders of either permission when biometric is installed.
  The page has tabs: **Schedules**, **Access levels** and **Validity dates**, plus a
  "Check an employee" search.
- **Terminal card (002)**: a new line, "Access: in sync / N waiting / failed".
- **Employees on terminal (002)**: each row gets an "Access" link to the employee's
  access view.
- **Company scoping**: the new models use `HorillaCompanyManager` on `company_id`.
  Level terminal and assignment choices are limited to the companies the user may see.
