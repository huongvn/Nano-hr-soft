---
description: "Task list for access control on EBKN FaceID terminals"
---

# Tasks: Access Control on EBKN FaceID Terminals

**Input**: `specs/004-access-control/`, which holds:

- `spec.md`, `plan.md`;
- `research.md` (R1–R7), `data-model.md`;
- `contracts/ui.md`, `contracts/ebkn-access.md`;
- `quickstart.md`.

**Tests**: required by constitution Principle II. Write each story's tests first and
watch them fail.

- Tests use fixed dates and an injected "today" (`access.today()` patched), never the
  real weekday.
- Gateway behaviour is tested with the 002 simulator (`biometric/ebkn/simulator.py`).

**Conventions**:

- **Tests**:
  `docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 python manage.py test biometric --keepdb --noinput`
- **Code changes in the gateway**: after editing, restart it with
  `docker restart nano-hr-soft-ebkn-1`.
- **Template and view changes**: reload gunicorn with
  `docker exec nano-hr-soft-web-1 python -c "import os,signal; os.kill(1, signal.SIGHUP)"`.
- **Throwaway files** created for checks are named `fhui_…` and deleted afterwards.

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

- [X] T001 Start the stack (`docker compose up -d`). Run the `biometric` suite to get
  a green baseline, and note the test count in `specs/004-access-control/live-check.md`
  (new file, "Baseline" section).
- [X] T002 Add a read-only gateway command for the live probe (research R1, "To
  verify"):
  - **`biometric/models.py`**: add the kind `READ_ACCESS = "read_access"` to
    `EbknCommand` (`KINDS`, `RUNNABLE`).
  - **`biometric/ebkn/commands.py`**: add a runner that sends `GetAccessTimeZone` for
    `TimeZoneNo` 0 and 1, then `GetUserData` for `args["user_id"]`. It returns the raw
    fields in `result`. It changes nothing on the terminal.
  - **Migration**: the choice change is part of `0008_access_control` (T005).
- [X] T003 With the terminal online, queue `read_access` for the test user from a
  `manage.py shell` one-liner. Record in `live-check.md` ("Factory values"):
  - zones 0 and 1;
  - `TimeSet1..5`, `UserPeriod_*` and `Enabled`.

  If the terminal is offline, record "pending" and continue: T026 settles the open
  points before release.

---

## Phase 2: Foundational (blocking all stories)

- [X] T004 Add the models to `biometric/models.py` (data-model.md), all with
  `HorillaCompanyManager` where they have a company.
  - **`AccessSchedule(HorillaModel)`**:
    - `name` Char(100), required, unique per company;
    - `company_id` FK `base.Company`, null;
    - `windows` JSON, `{"0": [[start, end], …], …, "6": []}`, all 7 keys present.
  - **`AccessLevel(HorillaModel)`**:
    - `name` Char(100), unique per company;
    - `company_id` FK, null;
    - `schedule` FK `AccessSchedule` **PROTECT**;
    - `devices` M2M `BiometricDevices`;
    - `Meta.permissions = [("manage_access_control", "Can manage access control")]`.
  - **`AccessAssignment(HorillaModel)`**:
    - `level` FK CASCADE;
    - `employee`, `department` and `company`: nullable FKs, CASCADE;
    - a `CheckConstraint`: exactly one target is set;
    - three conditional `UniqueConstraint`s: (level, employee), (level, department)
      and (level, company).
  - **`AccessValidityOverride(HorillaModel)`**:
    - `employee` OneToOne, CASCADE;
    - `valid_from` and `valid_to` Date, null;
    - `clean()` requires `valid_to ≥ valid_from` when both are set.
  - **`AccessControlSetting(HorillaModel)`**:
    - `company_id` OneToOne `base.Company`;
    - `validity_enabled` Bool, default False.
  - **`EbknAccessZone`** (plain model):
    - `terminal` FK `EbknTerminal` CASCADE;
    - `number` PositiveSmallInt 0–49, unique per terminal;
    - `key` Char(64), unique per terminal;
    - `sections` JSON (7 pairs, Sunday first);
    - `reserved` Bool;
    - `pushed` Bool, default False;
    - `in_use` Bool, default True;
    - `last_error` Text;
    - `updated_at` auto.
  - **`EbknUserState`**: add `time_sets` JSON, default `[]`, and `period` JSON,
    default `{}`.
- [X] T005 Generate `biometric/migrations/0008_access_control.py` with
  `makemigrations biometric -n access_control`. Check that its dependencies are only
  `biometric 0007` and the `base`/`employee` migrations already used. Run `migrate` in
  the container.
- [X] T006 [P] Register the audit history in `biometric/apps.py` `ready()`
  (research R6):
  - `auditlog.register` for `AccessSchedule`, `AccessLevel`
    (`m2m_fields={"devices"}`), `AccessAssignment`, `AccessValidityOverride` and
    `AccessControlSetting`;
  - guard against double registration.
- [X] T007 [P] Create the test fixtures in `biometric/tests/access_fixtures.py`:
  - one company, with departments "Admin" and "Warehouse";
  - employees with `EmployeeWorkInformation` (department, company, fixed
    `date_joining` and `contract_end_date`);
  - two approved EBKN terminals (devices plus `EbknTerminal`) with mappings
    (`BiometricEmployees`);
  - a user with `biometric.manage_access_control`, and one without.
- [X] T008 Write `biometric/tests/test_access_models.py` for the model constraints
  (exactly one target, uniqueness, PROTECT on schedule delete), then make it pass.

**Checkpoint**: the migration applies, and the baseline plus the model tests pass.

---

## Phase 3: User Story 1 - Restrict when employees may pass (P1) 🎯 MVP

**Goal**: schedules and levels, assigned to employees, departments or companies, are
enforced by the terminals within 1 minute.

**Independent test**: quickstart §3 steps 2–4 and 6 on the live terminal.

### Tests for User Story 1 (write first, see them fail)

- [X] T009 [P] [US1] Write `biometric/tests/test_access_core.py`:
  - **schedule validation**:
    - end ≤ start, overlap and a 6th window are rejected;
    - touching windows are allowed;
    - windows are sorted on save.
  - **`effective_windows`**:
    - direct, department and company coverage;
    - a union of two levels, merging overlapping or touching windows;
    - a terminal no level covers → `UNRESTRICTED`;
    - no level at all → `UNRESTRICTED`;
    - an inactive employee is not covered;
    - moving department changes coverage.
  - **`check_limits`**:
    - 6 windows on Monday → one violation naming the employee, the terminal and
      "Monday";
    - 49 distinct patterns on one terminal → one violation naming the terminal and
      "48";
    - a change within the limits → no violation.
- [X] T010 [P] [US1] Write `biometric/tests/test_access_ebkn.py` (encoder and sync):
  - **slot encoding**:
    - `k` slots equal the most windows on any day;
    - sections are in Sunday-first order;
    - a missing window becomes `0, 0`;
    - end 1440 → 1439.
  - **zone allocation**:
    - reserved zones are 0 and 1;
    - identical patterns share one number;
    - a pattern keeps its number across drains;
    - a released number is reused.
  - **user fields**:
    - unrestricted → `TimeSet1..5 = 0,1,1,1,1`;
    - limited with 2 slots → `z1, z2, 1, 1, 1`.
  - **drain with the simulator**:
    - `SetAccessTimeZone` for new zones is sent before `SetUserData`;
    - a zone `Fail` leaves its users queued with the reason, and other users still
      sync;
    - `EbknUserState.time_sets` is stored on OK.
  - **refusals**: a log with `Action=InvalidTZ` is stored and not applied to
    attendance (FR-015).
- [X] T011 [P] [US1] Write `biometric/tests/test_access_signals.py`. Each case below
  queues `EbknUserSync` rows for exactly the affected (terminal, user ID) pairs:
  - editing a schedule's windows;
  - changing a level's schedule, or adding or removing a terminal;
  - adding or deleting an assignment (employee, department or company);
  - changing `EmployeeWorkInformation.department_id` or `company_id`.

  Also assert that a company-wide assignment on 300 employees uses a bounded number
  of queries (`assertNumQueries` upper bound).
- [X] T012 [P] [US1] Write `biometric/tests/test_access_views.py` (schedules and
  levels):
  - **permissions**:
    - without `manage_access_control`, every write view returns 403 and changes
      nothing;
    - every GET is side-effect free.
  - **schedules**:
    - create, edit and delete;
    - deleting a schedule in use is refused, and the message lists the levels.
  - **levels**:
    - create a level with terminals and assignments;
    - a save over the limits is refused with the contract's message, and nothing is
      saved;
    - terminal and assignment choices exclude other companies.

### Implementation for User Story 1

- [X] T013 [US1] Implement the core in `biometric/access.py` (research R2):
  - `UNRESTRICTED`;
  - `normalize_windows()` (sort and merge);
  - `covering_assignments(employee)`, with the level, source and live department or
    company;
  - `effective_windows(employee, device)`;
  - `levels_for(employee, device)`;
  - `check_limits(employees=None, devices=None, overrides=None)`, which returns
    violations as dicts with translatable messages.

  Pattern counting uses the same slot encoding as the encoder, through a
  vendor-neutral `slot_patterns(windows)` that lives here.
- [X] T014 [US1] Add the schedule validation (FR-002): `AccessSchedule.clean()` in
  `biometric/models.py`, and the form in `biometric/access_forms.py`.
  - `ScheduleForm`: 7 days × up to 5 `HH:MM` pairs, serialised to `windows`;
  - "Copy to Mon–Fri" is done client-side;
  - an empty week needs a `confirm_never` checkbox.
- [X] T015 [US1] Add `LevelForm` in `biometric/access_forms.py`:
  - fields: name, company, schedule, `devices` (EBKN devices in the user's
    companies), and multi-selects for employees, departments and companies;
  - in `save()`, inside `transaction.atomic()`: write the level and the assignment
    rows, run `check_limits`, and roll back with `ValidationError` on violations
    (research R4).
- [X] T016 [US1] Implement the EBKN encoder in `biometric/ebkn/access.py`
  (research R1, `contracts/ebkn-access.md`):
  - `to_sections(slot)`: Sunday first, with `END_INCLUSIVE` set from T003/T026;
  - `pattern_key`;
  - `ensure_reserved(terminal)`;
  - `allocate(terminal, patterns)`: stable numbers, reusing released ones, and a
    `ZoneLimit` error beyond 48;
  - `release_unused(terminal)`;
  - `user_fields(employee, device, zones)`, which returns `TimeSet1..5`.
- [X] T017 [US1] Extend `biometric/ebkn/sync.py`:
  - `_plan()` adds `access = {"time_sets": [...]}` and `zones_to_push` from the
    encoder. A `ZoneLimit` becomes `plan["error"]` with a clear reason.
  - `sync_row()` sends `SetAccessTimeZone` for each zone not yet `pushed` before
    `SetUserData`. On zone failure it records `last_error` and fails the row without
    pushing the user.
  - `SetUserData` gets the `TimeSet1..5` fields.
  - `_done()` stores `time_sets` on `EbknUserState`.
  - `drain()` calls `release_unused` once at the end.
  - `drain_on_login` ensures the reserved zones.
- [X] T018 [US1] Add `mark_many(pairs)` to `biometric/ebkn/sync.py`: bulk queueing
  for many (terminal, user ID, employee) pairs, with a version bump and
  `bulk_create(ignore_conflicts=True)` in one transaction, then one `wake()`. Add
  `affected_pairs(levels=None, employees=None)` to `biometric/access.py`.
- [X] T019 [US1] Add receivers in `biometric/signals.py` for:
  - `AccessSchedule` post_save;
  - `AccessLevel` post_save and post_delete, plus `m2m_changed` on `devices`, which
    marks old and new terminals;
  - `AccessAssignment` post_save and post_delete;
  - `EmployeeWorkInformation`: pre_save and post_save on `department_id` and
    `company_id`.

  Each marks only the affected pairs, through `mark_many`.
- [X] T020 [US1] Add the views in `biometric/access_views.py` and the routes under
  `access/` in `biometric/urls.py` (contracts/ui.md):
  - the Access Control page with its tabs: schedules list, levels list;
  - schedule create, edit and delete;
  - level create, edit and delete.

  Each view uses `login_required`, `install_required` and `permission_required`
  (`manage_access_control` for writes), and POST for every write.
- [X] T021 [US1] Add the templates in `biometric/templates/biometric/access/`:
  - `index.html` (tabs);
  - `schedules.html`, with the week strip;
  - `schedule_form.html` (7 day rows, window rows, the night-window hint);
  - `levels.html`;
  - `level_form.html`, with the violations list.

  Use Canopi theme classes (`horilla_theme/BRAND.md`), no raw hex, and never show
  "Horilla".
- [X] T022 [US1] Add the Access Control submenu in `biometric/sidebar.py`, under
  Attendance after Biometric Devices. It is accessible with `manage_access_control` or
  `view_biometricdevices`, when biometric is installed.
- [X] T023 [US1] Show the sync status on the terminal card in
  `biometric/templates/biometric/ebkn/card_details.html`: "Access: in sync / N waiting
  / failed (reason)", from the queue rows, `EbknUserState.result` and
  `EbknAccessZone.last_error` (FR-014).
- [X] T024 [US1] Make T009–T012 pass. Run the full `biometric` suite.
- [X] T025 [US1] Run a load check, with the owner's OK given at the time (global rule,
  Điều 1). Take 1,000 simulated employees on one terminal and one company-wide
  level: time `check_limits` and `mark_many`. Target under 2 s. Record the result in
  `live-check.md`.
- [X] T026 [US1] Live check, quickstart §3 steps 2–4 and 6, on E2025040033 (owner
  present):
  - confirm the end-minute rule and fix `END_INCLUSIVE` in `biometric/ebkn/access.py`
    if needed;
  - record each scan and its result in `live-check.md`.

**Checkpoint**: US1 works end to end. This is the MVP.

---

## Phase 4: User Story 2 - Limit access to the employment period (P2)

**Goal**: valid-from/to dates from Work Information or an override. They reach the
terminals once a company switches them on, after a review.

**Independent test**: quickstart §3 step 5.

### Tests for User Story 2 (write first)

- [X] T027 [P] [US2] Add validity tests to `biometric/tests/test_access_core.py`:
  - `validity()` sources: override beats work info;
  - an empty side is open;
  - with the company switch off → `off`;
  - `status_today()` returns expired, not-yet-valid or valid against a fixed today.
- [X] T028 [P] [US2] Add tests to `biometric/tests/test_access_ebkn.py`:
  - `UserPeriod` encoding: 2026-12-03 → `(26<<16)+(12<<8)+3`;
  - open sides → 2000-01-01 and 2099-12-31;
  - `Used=No` when off or both sides are open;
  - the fields are present in `SetUserData`, and stored in `EbknUserState.period`.
- [X] T029 [P] [US2] Add signal tests to `biometric/tests/test_access_signals.py`. Each
  of these marks the right pairs:
  - changing `date_joining` or `contract_end_date`;
  - saving or deleting an override;
  - switching a company setting (all enrolled employees of that company).
- [X] T030 [P] [US2] Add view tests to `biometric/tests/test_access_views.py`:
  - the switch-on review lists exactly the enrolled employees outside their dates on
    the fixed today;
  - confirm switches on;
  - switch off;
  - override create, edit and remove;
  - 403 without the permission.

### Implementation for User Story 2

- [X] T031 [US2] Add to `biometric/access.py`: `today()`, `validity(employee)`,
  `status_today(employee)` and `review_list(company)` (research R5).
- [X] T032 [US2] Add `encode_date()` and `period_fields(employee)` to
  `biometric/ebkn/access.py`. Use them in `_plan()` and `SetUserData` in
  `biometric/ebkn/sync.py`, and store `period` in `_done()`.
- [X] T033 [US2] Add receivers in `biometric/signals.py`:
  - `EmployeeWorkInformation` `date_joining` and `contract_end_date`;
  - `AccessValidityOverride` post_save and post_delete;
  - `AccessControlSetting` post_save, which marks every enrolled employee of the
    company through `mark_many`.
- [X] T034 [US2] Add the Validity dates tab, switch-on review, switch-off and override
  modal: `OverrideForm` in `biometric/access_forms.py`, the views in
  `biometric/access_views.py`, and `validity.html`, `validity_review.html` and
  `override_form.html` in `biometric/templates/biometric/access/`.
- [X] T035 [US2] Make T027–T030 pass. Live check quickstart §3 step 5, and record it
  in `live-check.md`.

**Checkpoint**: US1 and US2 both work independently.

---

## Phase 5: User Story 3 - See who may pass where (P3)

**Goal**: one read-only view per employee, giving the effective access per terminal
and the sync state. Schedules and levels show where they are used.

**Independent test**: an employee with a direct level and a department level shows
both levels, the combined windows and "in sync".

### Tests for User Story 3 (write first)

- [X] T036 [P] [US3] Add view tests to `biometric/tests/test_access_views.py`:
  - the employee access view lists, per enrolled terminal, the levels with their
    source, the merged week grid, the validity dates with their source, the status
    badge, and the sync state (in sync, waiting, failed with reason);
  - a user who cannot view the employee gets 403;
  - the schedule and level pages list their usage.

### Implementation for User Story 3

- [X] T037 [US3] Add `describe(employee)` to `biometric/access.py`: per mapped
  terminal, the `EffectiveAccess` from data-model.md. "In sync" means no queue row,
  and the computed `time_sets`/`period` equal `EbknUserState`.
- [X] T038 [US3] Add the employee access view, "Check an employee" search, and usage
  lists on the schedule and level pages:
  - `biometric/access_views.py`;
  - `employee_access.html`, with the week grid, in
    `biometric/templates/biometric/access/`;
  - an "Access" link per row in
    `biometric/templates/biometric/ebkn/terminal_employees.html`.
- [X] T039 [US3] Make T036 pass. Check SC-006 live: for the test employee, the view
  matches a fresh `read_access` of the terminal (T002). Record it in `live-check.md`.

---

## Phase 6: Polish & Cross-Cutting

- [X] T040 Run the gates:
  - `uvx ruff@0.16.5 check .`;
  - Black 24.4.2 and isort 5.13.2 on the touched files only, without reformatting
    upstream files.
- [X] T041 Run the `biometric`, `employee`, `attendance` and `base` suites with all
  modules enabled. Run `manage.py check` with the owner's `HORILLA_DISABLED_APPS`.
  Crawl the new pages as admin and as a user without the permission: no 500s.
- [X] T042 Add a CHANGELOG `## [Unreleased]` → `### Added` entry: access control on
  EBKN terminals (schedules, access levels, validity dates, the new permission
  `biometric.manage_access_control`). Upgrade: `migrate`, then restart the `ebkn`
  service. Nothing changes on the terminals until levels are assigned or validity is
  switched on.
- [X] T043 Clean up: delete the live-check schedules and levels created for testing,
  restore validity to its previous state, and delete any `fhui_…` files. Commit on
  `004-access-control` only when the owner asks, as
  `[ADD] BIOMETRIC: Restrict when employees may pass EBKN terminals with schedules, access levels and validity dates`.
  Push and open the PR to `develops` only when asked.

---

## Dependencies & Execution Order

- **Setup (T001–T003)** → **Foundational (T004–T008)** → the stories.
  - T003 may stay "pending" until T026.
- **US1 (T009–T026)** is the MVP, and US2 and US3 build on it:
  - **US2** reuses `access.py`, the encoder and the sync path from US1.
  - **US3** reads everything from US1 and US2. It can start after US1, and shows
    validity once US2 is done.
- **Within each story**: tests → core (`access.py`) → encoder/sync → signals → views
  and templates → live check.
- **Polish (T040–T043)** comes last.

### Parallel opportunities

- T006 ∥ T007 (different files).
- **US1 tests**: T009 ∥ T010 ∥ T011 ∥ T012.
- **US2 tests**: T027 ∥ T028 ∥ T029 ∥ T030.
- T021 (templates) can be written beside T020 once the URL names are fixed.
- T016 (encoder) ∥ T013 (core), once `slot_patterns` is agreed: it lives in
  `access.py`.

## Implementation Strategy

1. **MVP = US1**. Restricting hours is the feature. Stop after T026 for the owner's
   review if needed.
2. **US2** adds validity dates behind a company switch: there is no surprise lock-out.
3. **US3** adds the read-only explanation view.
4. Each story ends with its live check on E2025040033, recorded in `live-check.md`.

---

## Phase 7: Review fixes (found by the owner on 2026-12-03)

- [X] T044 [US3] "Check an employee" with the box empty showed an error page (the view
  raised 404). Fix it in `biometric/access_views.py`
  (`access_employee_search`): with no or invalid employee, redirect back to Access
  Control with a "Choose an employee first." message. In
  `biometric/templates/biometric/access/index.html`, disable the Check button until
  an employee is chosen. Write the test first in
  `biometric/tests/test_access_views.py`.
- [X] T045 Click through every Access Control button in the browser (BrowserOS) as
  admin. Record what each does in `live-check.md`, and fix what fails, each with a
  test.
- [X] T046 [US1] Step wizard UI, as the owner asked on 2026-12-03 ("Cả hai"):
  - **Access Control page**: replace the tabs with a numbered stepper: 1 Schedules →
    2 Access levels → 3 Validity dates (optional). A step shows ✓ once it has data;
    the current step is marked with `aria-current="step"`.
  - **Level form**: split into 4 client-side steps: Details & schedule → Terminals →
    Given to → Review. Next/Back validate the current step. Review summarises the
    schedule week, terminals and people before Save. After a server error, the form
    opens on the step that holds it.
  - Server validation, URLs and tests stay as they are.
  - Files: `biometric/templates/biometric/access/_steps.html` (new),
    `biometric/templates/biometric/access/index.html`,
    `biometric/templates/biometric/access/level_form.html`, and
    `biometric/access_views.py` (step state and the schedule previews).
- [X] T047 [US1] Move Access Control to its own top-level menu, right after Attendance,
  as the owner chose on 2026-12-03.
  - **Menu**: `biometric/sidebar.py` gets `MENU`, `IMG_SRC` and `ACCESSIBILITY`, with
    submenus Schedules, Access levels and Validity dates. `"biometric"` is added to
    `SIDEBARS` in `horilla/settings/base.py`, after `"attendance"`.
  - **Unchanged**: Biometric Devices stays under Attendance.
  - **URLs**: submenu links drop query strings, so each step gets its own path:
    `access/schedules/`, `access/levels/`, `access/validity/`. `access/` and
    `?tab=` keep working.
  - **Icon**: `biometric/static/biometric/images/access-control.svg`, in the style of
    the other menu icons.
  - **Tests**: the menu is shown to holders of `manage_access_control` or
    `view_biometricdevices` while biometric is installed, and hidden otherwise.
