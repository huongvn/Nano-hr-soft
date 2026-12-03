# Feature Specification: Access Control on EBKN FaceID Terminals

**Feature Branch**: `004-access-control`

**Created**: 2026-12-03

**Status**: Draft

**Input**: User description: "Access control for EBKN FaceID terminals. Decide WHEN
enrolled employees may pass at a terminal: schedules with weekly time windows, access
levels (terminals + schedule) assigned to employees, departments or companies, and
per-employee valid-from/to dates. EBKN only, with a model that ZKTeco and Hikvision
can join later." The owner's decisions are recorded below under Clarifications.

## Context

Feature 002 connected the EBKN FaceID terminals.

- **Today**: an employee enrolled on a terminal is let through at any hour, on any
  day, for as long as they are enrolled. **The app has no way to say "only during
  office hours" or "only until the contract ends".**
- **The terminals can already do it.** A terminal stores access schedules and
  per-person validity dates. It refuses a recognised face outside them.

**Reference model.** Both major vendors use the same model (research, 2026-12-03):

- **ZKTeco** (ZKBio CVSecurity and its terminals): a time zone with daily windows, and
  an access level = doors + time zone, assigned to people or departments.
- **Hikvision** (HikCentral and its face terminals): a schedule template (a weekly plan
  plus holidays), and an access level = doors + schedule, assigned to people or
  departments. Levels are applied to the devices.

This feature adopts that model, so another vendor's terminals can be added later
without changing how HR works.

**EBKN limits** (from its protocol):

- **Per terminal**: at most **50** stored time patterns. Each pattern holds **one**
  window per weekday.
- **Per person**: at most **5** patterns on a terminal, so at most 5 windows on any
  one day.
- **Per person, dates**: one valid-from / valid-to date range.

These limits shape the validation rules below.

## Clarifications

### Session 2026-12-03 (owner, before the spec)

- Q: Which model? → A: **Access levels**, as ZKTeco and Hikvision do it.
  - A schedule is a set of weekly time windows.
  - An access level is a set of terminals plus one schedule.
  - Levels are assigned to employees, departments or companies.
  - A person can hold several levels.
- Q: What is in the first version? → A: Schedules, access levels and **valid-from/to
  dates**. Not in this version:
  - holidays;
  - monitoring of refused scans and door status;
  - remote door control;
  - visitors;
  - anti-passback, interlock and multi-person opening.
- Q: Which terminals? → A: **EBKN only**, but schedules and levels must not depend on
  the vendor.
- Q: What happens to an employee with no access level? → A: **Always allowed**. This is
  today's behaviour, so the feature can be rolled out gradually.
- Q: How many windows per day may a schedule have? → A: **Up to 5**, the terminal's
  maximum.
- Q: Where do the valid-from/to dates come from? → A: By default, from the employee's
  Work Information: Joining Date → Contract End Date. HR can override them per
  employee.
- Q: How do changes reach the terminals? → A: **Automatically**, like the employee sync
  in 002. Changes are queued while a terminal is offline, and each terminal shows its
  sync status.
- Q: Who manages access control? → A: Holders of a **new, dedicated permission**.
- Q: An employee is enrolled on terminals A and B, and their only level covers A. What
  happens on B? → A: **B is unrestricted.** Enrolment (002) decides *which* terminals a
  person may use; access levels only limit *when*.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Restrict when employees may pass (Priority: P1)

A security or HR officer defines the company's access hours once:

- **"Office hours"**: Monday to Friday 07:00–19:00, Saturday 07:00–12:00, Sunday closed.
- **"Main gate – office"**: an access level that combines the main-gate terminals with
  "Office hours".

The officer assigns the level to the Administration department. From then on, an
Administration employee who shows their face at the main gate on Sunday, or at 21:00
on a weekday, is refused by the terminal. The same employee passes normally at 08:00
on a Tuesday.

**Why this priority**: this is the feature. Without it, every enrolled person can enter
at any time, and the business cannot limit access to working hours.

**Independent Test**:

1. Create a schedule that allows only the next 10 minutes of today. Create a level with
   one terminal and that schedule, and assign it to one test employee enrolled on that
   terminal.
2. Scan inside the window: the terminal lets the employee through, and attendance
   records it.
3. Scan after the window ends: the terminal refuses the employee, and no attendance is
   recorded.

**Acceptance Scenarios**:

1. **Given** a schedule with a weekday's windows set, **When** it is saved, **Then**
   each window has a start before its end, windows on the same day do not overlap, and
   a day has at most 5 windows. A day with no window is closed for that schedule.
2. **Given** an access level with terminals and a schedule, **When** it is assigned to
   an employee, a department or a company, **Then** every employee it covers (now or
   later, while they belong to it) is restricted on those terminals to the schedule's
   windows.
3. **Given** an employee covered by two levels on the same terminal, **When** they scan,
   **Then** they pass if the time falls in a window of either level.
4. **Given** an employee with at least one level, **When** they scan on an enrolled
   terminal that none of their levels covers, **Then** they pass at any time.
5. **Given** an employee with no level at all, **When** they scan, **Then** nothing
   changes from today: they pass at any time on every terminal they are enrolled on.
6. **Given** a terminal is online, **When** a schedule, level or assignment changes,
   **Then** the terminal enforces the new rules within one minute, with no manual step.
7. **Given** a terminal is offline, **When** rules change, **Then** the change is queued
   and applied when the terminal reconnects. The terminal shows that changes are
   waiting.
8. **Given** a scan is refused for being outside the allowed time, **When** the
   terminal reports it, **Then** it never becomes attendance.

---

### User Story 2 - Limit access to the employment period (Priority: P2)

HR wants a person to pass only while they are employed. A new hire who joins on
15 December must not get in before that day. A contractor whose contract ends on
31 December must be refused from 1 January, even if nobody remembers to remove them
from the terminal.

**Why this priority**: it closes the most common gap, people who keep access after
their contract ends. It works even with no schedules defined.

**Independent Test**:

1. Set a test employee's Contract End Date to yesterday.
2. Scan: the terminal refuses them.
3. Clear the date, or override it with a later date, and scan again: they pass.

**Acceptance Scenarios**:

1. **Given** an employee with a Joining Date and a Contract End Date in Work
   Information, **When** they are enrolled on a terminal, **Then** the terminal accepts
   them only from the joining date through the contract end date, both inclusive.
2. **Given** one or both dates are empty, **When** access is evaluated, **Then** the
   missing side is open: no start limit, or no end limit.
3. **Given** HR sets an override date range for an employee, **When** the employee
   scans, **Then** the override is used instead of the Work Information dates. Removing
   the override returns to the Work Information dates.
4. **Given** the Joining Date or Contract End Date changes in Work Information, **When**
   no override is set, **Then** every terminal the employee is enrolled on receives the
   new dates automatically.
5. **Given** an employee's validity has ended, **When** HR looks at that employee's
   access, **Then** the app shows the dates as expired, and gives the date they ended.

---

### User Story 3 - See who may pass where, and whether terminals agree (Priority: P3)

Before a manager asks "why couldn't Lan get in on Saturday?", the officer opens the
employee's access page. It shows, for each terminal the employee is enrolled on:

- whether access is unrestricted or limited, and by which levels;
- the combined windows for each weekday;
- the valid-from/to dates and where they come from (Work Information or override);
- whether that terminal is up to date with these rules.

**Why this priority**: access rules come from several places (employee, department,
company, dates). Without one view of the result, no one can answer access questions or
trust the terminals.

**Independent Test**:

1. Give an employee one level through their department and one directly.
2. Open their access page: it lists both levels, the combined windows per terminal, and
   "in sync" once the terminal has the rules.

**Acceptance Scenarios**:

1. **Given** an employee covered directly and through their department, **When** their
   access page is opened, **Then** both levels are listed, each with its source
   (employee, department or company).
2. **Given** a terminal has not yet received a change, **When** a page shows that
   terminal, **Then** it says changes are waiting, or that they failed with the
   terminal's reason.
3. **Given** a schedule or a level, **When** it is opened, **Then** it lists the levels
   that use it, or the employees, departments and companies it is assigned to.

---

### Edge Cases

- **Terminal limits.** If saving a schedule, level or assignment would give a person
  more than 5 windows on one day on a terminal, the save is refused. It is also refused
  if a terminal would need more than 48 distinct time patterns. The message names the
  employee or terminal and the limit, so the officer knows what to change. Nothing is
  half-applied.
- **Overlapping levels.** Two levels on the same terminal with overlapping windows, for
  example 07:00–12:00 and 11:00–15:00, combine into one window (07:00–15:00). Merged
  windows do not count twice against the limit.
- **Windows past midnight.** A night window such as 22:00–06:00 is entered as two
  windows: 22:00–24:00 on one day and 00:00–06:00 on the next. The schedule editor makes
  this clear. A window cannot have its end before its start.
- **A schedule with no windows** means "never". A level that uses it locks its
  employees out of its terminals. The schedule editor warns about this before saving.
- **Changing departments.** An employee who moves from a department with a level to one
  without loses the old level, and gains the new department's level, automatically.
- **Several companies.** Levels, schedules and assignments belong to a company. A level
  can only include terminals and employees the officer may see.
- **Deleting a schedule** that a level uses is refused, and the levels using it are
  listed. **Deleting a level**, or removing an assignment, returns the affected
  employees to their remaining levels, or to unrestricted if none remain.
- **Inactive employees.** Deactivated employees are already disabled on the terminals
  (002). Access control does not re-enable them.
- **Terminal clock.** Windows and dates are evaluated by the terminal against its own
  local clock, which 002 keeps in sync with the server.
- **Users not linked to an employee.** Terminal users that are not linked to an
  employee, such as people enrolled locally on the terminal, are left as they are.
- **Rolling back.** Removing every level returns all employees to unrestricted, as
  before the feature.
- **The terminal refuses changes.** For example, it rejects a pattern. The terminal
  shows the failure and its reason. The other terminals are not affected.

## Requirements *(mandatory)*

### Functional Requirements

**Schedules**

- **FR-001**: Authorised users MUST be able to create, edit and delete schedules. A
  schedule has a name, a company and, for each weekday, 0 to 5 time windows. Each
  window has a start and an end, to the minute.
- **FR-002**: Saving a schedule MUST reject a window whose end is not after its start,
  windows that overlap on the same day, and more than 5 windows on one day.
- **FR-003**: A schedule MUST NOT depend on the terminal vendor. It describes only
  weekdays and times.

**Access levels and assignment**

- **FR-004**: Authorised users MUST be able to create, edit and delete access levels.
  An access level has a name, a company, one schedule and one or more terminals.
- **FR-005**: An access level MUST be assignable to individual employees, to
  departments and to companies. A department or company assignment covers every active
  employee who belongs to it at any moment. Coverage follows employees as they move.
- **FR-006**: For each employee and each terminal they are enrolled on, the system MUST
  compute the effective access:
  - **unrestricted** if no level covering that employee includes that terminal;
  - otherwise, **the union of the windows**, per weekday, of every level covering the
    employee that includes that terminal.
- **FR-007**: An employee covered by no level at all MUST remain unrestricted on every
  terminal they are enrolled on.
- **FR-008**: Access levels MUST NOT enrol or unenrol anyone. Which terminals a person
  is on is still decided by the enrolment from 002.

**Validity dates**

- **FR-009**: Each enrolled employee MUST have valid-from / valid-to dates on the
  terminals. By default they come from Work Information: Joining Date → Contract End
  Date. An empty date means no limit on that side.
- **FR-010**: Authorised users MUST be able to set an override date range on an
  employee, and to remove it. While set, the override replaces the Work Information
  dates on every terminal.
- **FR-011**: A change to the Joining Date, the Contract End Date or the override MUST
  reach every terminal the employee is enrolled on, as any other change does.
- **FR-011a**: Validity dates MUST NOT be sent to the terminals until an authorised
  user switches them on for the company. Before switching them on, the user MUST see
  the enrolled employees who would then be refused, because their dates have expired
  or are not yet valid. They can fix those dates first.

**Reaching the terminals**

- **FR-012**: Any change to schedules, levels, assignments, validity dates, enrolment or
  department membership that alters an employee's effective access MUST be sent to the
  affected terminals automatically. It MUST be queued while a terminal is offline, and
  sent one request at a time, as in 002.
- **FR-013**: Before a change is saved, the system MUST check it against each affected
  terminal's limits: at most 5 windows per person per day, and at most 48 distinct
  time patterns per terminal (the terminal's 50, less the two kept for "any time"
  and "never"). A change that exceeds a limit MUST be refused as a
  whole, with a message that names the employee or terminal and the limit.
- **FR-014**: Each terminal MUST show whether its access rules are in sync, waiting or
  failed. A failure MUST show the terminal's reason. Each employee's access view MUST
  show the same status per terminal.
- **FR-015**: Scans the terminal refuses for time or date reasons MUST NOT create
  attendance.

**Visibility, permissions and audit**

- **FR-016**: An employee's access view MUST show, per enrolled terminal:
  - unrestricted or limited;
  - the levels involved, each with its source (employee, department or company);
  - the combined windows per weekday;
  - the validity dates and their source;
  - an "expired" or "not yet valid" status when today is outside the dates;
  - the sync status.
- **FR-017**: Schedules, levels, assignments and overrides MUST be managed only by
  holders of a new, dedicated access-control permission, within the companies they may
  see. Other users MAY view an employee's access only where they may already view that
  employee's biometric enrolment.
- **FR-018**: Every create, change and delete of a schedule, level, assignment or
  override MUST be recorded with who made it and when.
- **FR-019**: Deleting a schedule that a level uses MUST be refused, and the refusal
  MUST list those levels. Deleting a level or an assignment MUST recompute the
  affected employees' access.

### Key Entities

- **Access schedule**: a named, company-owned weekly pattern. It holds, per weekday, a
  list of up to 5 non-overlapping time windows. It is vendor-neutral.
- **Access level**: a named, company-owned pairing of one access schedule with a set of
  terminals.
- **Access assignment**: links an access level to an employee, a department or a
  company. It records who created it and when.
- **Validity override**: an optional valid-from / valid-to date range for one employee.
  It replaces the Work Information dates.
- **Effective access** (derived, per employee and terminal): unrestricted, or the
  combined windows per weekday, plus the validity dates. It is what the terminal must
  hold.
- **Terminal access state** (per terminal): the time patterns the terminal holds, and
  whether its rules are in sync, waiting or failed, with the reason. It extends the
  terminal records of 002.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a real EBKN terminal:
  - 100% of scans inside an employee's allowed windows and dates are accepted;
  - 100% of scans outside them are refused;
  - a refused scan never creates attendance.
- **SC-002**: A change to a schedule, level, assignment or date is enforced by an
  online terminal within 1 minute. A terminal that was offline enforces all waiting
  changes within 1 minute of reconnecting.
- **SC-003**: An officer can create a schedule, create a level and assign it to a
  department in under 5 minutes, without help.
- **SC-004**: 0 saved configurations exceed a terminal's limits. Every refusal names
  the employee or terminal and the limit.
- **SC-005**: Employees with no access level see no change: 100% of their scans are
  accepted, as before the feature.
- **SC-006**: For every employee checked, the access view matches what the terminal
  actually holds: windows, dates and status.
- **SC-007**: An employee whose contract end date has passed is refused from the next
  day, with no manual step by HR.

## Assumptions

- **Terminals**: only EBKN terminals added and approved through 002. Other device types
  are out of scope, but nothing in the schedules or levels is EBKN-specific.
- **What the terminal does**: the terminal enforces the rules. The app's job is to keep
  each terminal's stored rules equal to the effective access.
- **Refusal records**: refusal records sent by the terminal are kept like any terminal
  log. They are not attendance, and a screen to monitor them is a later feature.
- **Holidays**: they are not considered. On a public holiday, the normal weekday
  windows apply.
- **Unrestricted access**: it is stored on the terminal as "any time, every day", so
  the terminal never refuses such a person.
- **Users from 002**: the people already enrolled by 002 start unrestricted. Validity
  dates take effect only when a company switches them on (FR-011a), after reviewing
  who would be refused.
- **Time zone**: the terminal's local time zone, already set by 002, is the time zone of
  every window and date.
