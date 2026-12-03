# Implementation Plan: Access Control on EBKN FaceID Terminals

**Branch**: `004-access-control` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-access-control/spec.md`

## Summary

HR defines **schedules** (weekly windows, up to 5 per day) and **access levels**
(terminals + schedule), and assigns levels to employees, departments or companies.
Each employee also gets **valid-from/to dates**: from Work Information, or an override.
They are sent to the terminals only after a company switches them on, following a
review of who would be refused.

**Technical approach** (research R1–R7):

- **A vendor-neutral core** (`biometric/access.py`) computes each employee's effective
  access per terminal and checks the terminal limits at save time.
- **An EBKN encoder** (`biometric/ebkn/access.py`) turns the effective access into
  terminal time zones and the `TimeSet`/`UserPeriod` fields of the user record:
  - zones 0 and 1 are reserved ("any time" and "never");
  - 48 zones are shared and de-duplicated by pattern, with stable numbers.
- **The 002 push path is reused.** Every change marks the affected users dirty in the
  existing `EbknUserSync` queue. The drain pushes the zones each user needs first,
  then the user record.
- **Defaults accepted by the owner** (2026-12-03, "làm đi"):
  - holidays are ignored;
  - a night window is entered as two windows;
  - refused scans are stored but not shown;
  - FR-011a is kept.

## Technical Context

**Language/Version**: Python 3.12, Django 5.2

**Primary Dependencies**: all already installed:

- the 002 EBKN gateway: `websockets`, `defusedxml`;
- `django-auditlog`, through Horilla;
- HTMX and the Canopi theme.

**Storage**: PostgreSQL 16. There are 6 new tables and 2 new columns on
`EbknUserState`, in migration `biometric 0008`.

**Testing**: Django `TestCase` in `biometric/tests/`, using the 002 terminal simulator
for the gateway. There is also a live check on terminal E2025040033 (quickstart §3).

**Target Platform**: Linux containers: the web service, the `ebkn` gateway (one
replica) and the scheduler.

**Project Type**: Django monolith. The `biometric` app, plus a sidebar entry under
Attendance.

**Performance Goals**:

- an online terminal enforces a change within 1 minute (SC-002);
- the limits check takes under 2 s for a company-wide change on about 1,000 enrolled
  employees.

**Constraints**:

- **Terminal**: 50 zones, of which 2 are reserved; 5 `TimeSet`s per user; one window
  per weekday per zone.
- **Gateway**: one request at a time per terminal (002).
- **Scope**: no new dependency, and no change to other device types.

**Scale/Scope**:

- about 10 terminals and about 1,000 employees per install;
- 5 new models plus one gateway table;
- about 8 screens or partials;
- 1 migration.

## Constitution Check

*GATE: must pass before Phase 0 research; re-checked after Phase 1 design.*

Constitution v1.1.0.

| Principle | How this feature complies | Status |
|---|---|---|
| I. Optional Modules Stay Optional | `biometric` is not in `OPTIONAL_APPS`. The new code depends only on `base`, `employee` and `biometric`. No optional app is imported or referenced. The sidebar entry is guarded like the existing Biometric Devices entry (`biometric_app_exists` and `is_installed`). | PASS |
| II. Tested Change | Tests are written first for each user story: schedule validation, effective access, the limits check, zone allocation and push order (simulator), the user fields, validity and the switch, signals, permissions, and `InvalidTZ` never becoming attendance. Tests use fixed dates and an injected "today", never the real weekday. | PASS |
| III. Scoped and Secure by Default | New models use `HorillaCompanyManager`. Every view uses `login_required`, `install_required` and `permission_required` (the new `manage_access_control` for writes). Every write is a POST. Choices are limited to the user's companies. Names are escaped by the templates. | PASS |
| IV. Data and Upgrade Safety | One migration in `biometric` (0008), with no optional-app dependency. Nothing changes on the terminals until someone assigns a level: unrestricted users are encoded as "any time". Validity dates stay off until a company switches them on (FR-011a). Disabling biometric does not touch the data. No **Breaking** entry is needed. The upgrade note is: run `migrate`, then restart the `ebkn` gateway. | PASS |
| V. Conventions and Quality Gates | Models extend `HorillaModel`, except the gateway bookkeeping table, which follows the existing `EbknUserSync`. HTMX views follow `ebkn_views.py`. The audit trail uses Horilla's auditlog. The existing push path is reused, not duplicated. ruff, Black and isort pass. Commit as `[ADD] BIOMETRIC:`, with a CHANGELOG `Added` entry. | PASS |
| Constraint: background jobs | No new job: pushes go through the existing `ebkn` gateway drain. | PASS |
| Workflow | Branch `004-access-control` from `develops`; PR to `develops` only. | PASS |

**Post-design re-check**: PASS.

- `EbknAccessZone` is not a `HorillaModel`, on purpose. It is gateway bookkeeping
  written by the gateway, like `EbknUserSync` and `EbknCommand` in 002.

## Project Structure

### Documentation (this feature)

```text
specs/004-access-control/
├── spec.md
├── plan.md                  # this file
├── research.md              # R1–R7
├── data-model.md
├── contracts/
│   ├── ui.md                # screens, actions, permissions, messages
│   └── ebkn-access.md       # SetAccessTimeZone and SetUserData access fields
├── quickstart.md            # automated, live and limits checks
├── checklists/requirements.md
└── tasks.md                 # next: /speckit-tasks
```

### Source Code (repository root)

```text
biometric/
├── access.py                       # new: vendor-neutral effective access, validity, limits
├── access_views.py                 # new: schedules, levels, validity, employee access view
├── access_forms.py                 # new: schedule editor, level form, override form
├── ebkn/
│   ├── access.py                   # new: slot encoding, zone allocation, user fields
│   └── sync.py                     # _plan adds TimeSet/UserPeriod; drain pushes zones first
├── signals.py                      # + work-info, schedule, level, assignment, override, setting receivers
├── models.py                       # + AccessSchedule, AccessLevel, AccessAssignment,
│                                   #   AccessValidityOverride, AccessControlSetting,
│                                   #   EbknAccessZone; EbknUserState.time_sets/period
├── migrations/0008_access_control.py
├── sidebar.py                      # + Access Control submenu
├── urls.py                         # + access/ routes
├── apps.py                         # auditlog.register for the new models
├── templates/biometric/access/     # new: tabs, schedule editor, level form, validity, employee access
├── templates/biometric/ebkn/       # terminal card line, "Access" link on terminal employees
└── tests/
    ├── test_access_core.py         # new
    ├── test_access_ebkn.py         # new (simulator)
    └── test_access_views.py        # new
specs/004-access-control/live-check.md   # written during the live check
CHANGELOG.md                              # Added entry
```

**Structure Decision**: everything stays in the `biometric` app, next to the 002 EBKN
code it extends. The vendor-neutral core is a separate module from the EBKN encoder,
so another vendor's encoder can be added later without touching schedules, levels or
the screens.

## Complexity Tracking

No constitution violations to justify.
