# Live check: Access Control (004)

**Terminal**: E2025040033 (CP-K11-1000), terminal record 2.

**Test user**: terminal user 1 = "Nguyễn Văn Hưởng Test".

## Baseline (T001), 2026-12-03

- The `biometric` suite ran 147 tests: **OK**.
- **Stack note**: `docker compose up -d` recreated `web` from an old image
  (`nano-hr-soft-web:latest`, built 2026-11-30, without `defusedxml`). Web then
  crashed on start with `ModuleNotFoundError: defusedxml`.
  - **Fix**: re-tag the newer image built from the same Dockerfile on 2026-12-02:
    `docker tag nano-hr-soft-ebkn:latest nano-hr-soft-web:latest`, then
    `docker compose up -d --no-build web`. Web is healthy.
  - **Rollback**: `docker tag 695d1882bcfb nano-hr-soft-web:latest`.
  - The `scheduler` container still runs its 2026-11-30 image.

## Factory values (T003), 2026-12-03, read with the `read_access` command

| Item | Value |
|---|---|
| Zones 0, 1, 2 | `TimeSection_0..6 = "0, 1439"` on every day ("any time") |
| User 1 `TimeSet1..5` | `0, 0, 0, 0, 0` |
| User 1 `UserPeriod_Used` | `No` |
| User 1 `UserPeriod_Start` / `End` | `257` / `257` = `(0<<16)+(1<<8)+1` = 2000-01-01 (the date encoding is confirmed) |
| User 1 `Enabled` / `Privilege` | `Yes` / `User` |

**Consequences for the design (research R1)**:

- **Every zone allows any time** on a factory terminal. A restricted user's unused
  `TimeSet`s must point at a zone that allows **nothing**. The reserved "never" zone
  (1) is required, and it must be pushed before any restricted user.
- **Zone 0 = "any time"** already matches the factory contents. `TimeSet1..5 = 0`
  (the factory default) is unrestricted, and so is the app's encoding
  `0, 1, 1, 1, 1`.
- **Still open, for T026**: whether the end minute is inclusive (scan at the end
  minute), and whether the terminal combines several `TimeSet`s as "any of".

## Automated checks, 2026-12-03

- **biometric**: 206 tests OK (147 before and 59 new): access models, windows,
  effective access, limits, validity, the EBKN encoder and push order (simulator),
  signals, screens, and `InvalidTZ` never becoming attendance.
- **biometric + employee + attendance + base**: 895 tests **OK**.
- **Startup with the owner's `HORILLA_DISABLED_APPS`**: `manage.py check` reports no
  issues.
- **Gates**: ruff, Black 24.4.2 and isort 5.13.2 pass. Only the files touched by
  004 were formatted.
- **Smoke test on the live stack**, as superuser: every Access Control page returns
  200 and none shows "Horilla":
  - the three tabs;
  - new schedule and new level;
  - the employee access view;
  - the override form;
  - the validity review;
  - the device list.

  Opening them queued nothing (GET has no side effects).

## Load check (T025), 2026-12-03, run with the owner's OK

- **Command**: `biometric/tests/load_access.py`, run explicitly; the test runner
  does not discover it.
- **Data**: 1,000 employees enrolled on one terminal, and one company-wide level.
- **Bulk queueing** (the assignment signal → `mark_many`): **0.14 s** for 1,000 rows.
- **`check_limits`** on the terminal: **0.05 s**, no problems.
- **Target**: under 2 s for each (plan.md). **PASS**.

## Live terminal checks (T026, T035, T039), 2026-12-03

**Setup**:

- The owner scanned on E2025040033; the server and terminal clocks differed by 1 s.
- Test records were named `fhui-live …` and created through the ORM, so the real
  signals and the gateway drain ran.
- After each change, I read back what the terminal holds with `read_access`.

| Step | Rules on the terminal | Scan | Terminal | App | Result |
|---|---|---|---|---|---|
| 2 | Thursday 10:28–10:36 (zone 2 = `628, 635`, `TimeSet 2,1,1,1,1`) | 10:35:01 | let through | log 15, attendance out 10:35:01 | ✅ allowed in the window |
| 3 | same | 10:35:01, the last minute | let through | as above | ✅ **the end minute is inclusive**; `END_INCLUSIVE = True` (send `end − 1`) is right |
| 2 | same | after 10:36 | "Not accessable time", door shut | no log, attendance unchanged | ✅ refused |
| 4 | level A 10:41–10:45 plus level B 10:48–10:52 (`TimeSet 3,4,1,1,1`) | 10:41:02 | let through | log 16, applied | ✅ |
| 4 | same | in the gap | "Not accessable time" | no log | ✅ |
| 4 | same | 10:48–10:51 | let through | **no log**, even after re-fetching from the terminal | ✅ access: **the terminal ORs the TimeSets**. ⚠️ See the note on logs below |
| 4 | both levels deleted (`TimeSet 0,1,1,1,1`) | 10:58:55 | let through | log 17, applied | ✅ back to unrestricted |
| 5 | validity on for ABC; override `valid_to = 2026-12-02`; terminal `UserPeriod Yes 257 1707010` | ~11:00 | "**expired**", refused | no log | ✅ |
| 5 | override removed: Work Information 2026-12-01 → open; terminal `Yes 1707009 6491167` | 11:06:17 | "verified", let through | log 18, applied | ✅ |
| 6 | offline: network unplugged; a level allowing only 03:00–04:00 assigned | – | – | card: "Access rules: 1 waiting" | ✅ queued |
| 6 | network plugged back in | – | – | reconnected 11:09:41, pushed 11:09:39–41 (within seconds), card "in sync" | ✅ SC-002 |
| 6 | same | after reconnect | "Not accessable time" | no log | ✅ the queued change was applied |

**Refused scans leave no log.**

- The terminal does not store or send refused scans: none for "Not accessable time",
  none for "expired".
- `GetDeviceInfoExt UseFailLog` answers "Invalid Param" on this model.
- So a refusal never creates attendance (FR-015), and the app cannot list refusals.
  This matches the spec: monitoring refused scans is a later feature.

**A scan the door accepted, but the terminal did not log** (step 4, 10:48–10:51).

- It was a few minutes after a refused attempt. The terminal very likely suppresses a
  repeat verification within a few minutes.
- `ReverifyTime` is "Invalid Param" here, so this cannot be confirmed.
- It is terminal behaviour, unrelated to access control, but it can hide a real
  passage from attendance.

**SC-006, after clean-up**:

- The terminal holds `TimeSet 0,1,1,1,1` and `UserPeriod_Used=No`.
- Zone 0 is `0, 1439` and zone 1 is `0, 0`.
- `access.describe()` gives `in_sync`, unrestricted, the same time sets and
  `{used: False}`. **It matches.**

**Clean-up**:

- deleted: every `fhui-live` level and schedule, the ABC validity setting (it was
  absent before), and the override;
- the queue is empty.

The terminal keeps the app's reserved zones 0 ("any time") and 1 ("never"). Zones 2–4
still hold the old test sections, but no user points at them: they are marked
released, and will be reused and rewritten when needed.

## UI review in the browser (T044, T045), 2026-12-03

- **Tool**: BrowserOS, as admin; the owner signed in.
- **Every Access Control button** was clicked through on the live stack:
  - new and edit schedule, "Copy Monday";
  - new and edit level, with select2 terminals and employees;
  - delete a schedule in use (refused, naming the level);
  - delete a level and a schedule;
  - "Check an employee";
  - validity review, then switch on and off;
  - override save and remove;
  - the terminal card line;
  - the Access link on the terminal employees page.

**Found and fixed**:

| Problem | Fix |
|---|---|
| "Check" with the box empty showed an error page (404), reported by the owner | It goes back with "Choose an employee first.", and the button stays disabled until an employee is chosen. Test `EmployeeSearchTests`. |
| The three tabs were stacked vertically | The theme's horizontal `oh-general__tabs`, with `aria-current` on the active tab |
| The week grid ran on one line (`flex-column` is not in the theme) | One row per day, on the schedule list and the employee page |
| Status dots never showed: `oh-dot` and `oh-badge` are not in the loaded CSS | A shared `_status.html` pill: text plus an icon plus a tint (in sync, waiting, failed, on/off, unrestricted, expired, not yet valid), never colour alone |
| Messages appeared twice: an inline copy with a wrong class, plus the theme toast | The inline copies are removed; the toast remains |
| Schedule errors were listed only at the top | Each error shows under its day. The summary has `role="alert"`, takes focus and links to the days. |
| Multi-selects were blank, and terminals read "E2025040033 - ebkn" | Placeholders ("Choose terminals"…), and terminal names alone |
| Bare "No schedules yet" | An empty state with an icon, a title and a hint. The "New" button is not repeated. |
| The override form had no Cancel | Cancel added |

**Not app bugs**:

- A click sent while the page was still loading was lost. This happened only with the
  automated tool.
- One "Remove override" was aborted by navigating away straight after the click.
  Repeated properly, it works.
- One empty response came during a gunicorn reload.

**Clean-up**:

- deleted: the `fhui-ui` schedule and level, through the UI;
- the override was removed;
- the ABC validity row the switch created was deleted (it was absent before).

The terminal state is back to `TimeSet 0,1,1,1,1` and `UserPeriod No`.
`biometric` tests: 208 OK.

## Step wizard (T046), 2026-12-03, checked in BrowserOS

**Access Control page**: the tabs became a stepper: 1 Schedules → 2 Access levels → 3
Validity dates (optional).

- Each step has a number, a title and a one-line hint.
- A step with data shows ✓ and green; the current step is filled and bold, with
  `aria-current="step"`.
- After a schedule was created, step 1 showed ✓ and step 2 became current.

**Access level form**: four steps: Details & schedule → Terminals → Given to →
Review & save.

| Check | Result |
|---|---|
| Next on an empty step 1 | stays on step 1: "Enter a name.", "Choose a schedule." |
| Schedule chosen | its week preview shows under the field |
| Next on step 2 with no terminal | "Choose at least one terminal." |
| Review | name, schedule with its week, terminals and people. With nobody chosen, a warning that the level limits no one. |
| Save | the level is saved; the list shows "1 waiting", then the terminal syncs |
| Server-side error | the form opens on the step that holds it (test) |

**Fixed during the check**:

- A screen-reader-only "(done)" was visible, because the theme has no
  `visually-hidden`; there is now a local `access-sr-only`.
- select2 placeholders were measured while the step was hidden; they are redrawn on
  show.
- The step heading was focused on page load. Focus now moves only on step changes.

**Clean-up**: the `fhui-ui` schedule and level were deleted. The terminal is back to
`TimeSet 0,1,1,1,1`, `UserPeriod No`. `biometric` tests: 210 OK.

## Top-level menu (T047), 2026-12-03, checked in BrowserOS

- **Menu order**: Employee, Attendance, **Access Control** (lock icon), Leave,
  Reports. Access Control is highlighted on its pages.
- **Access Control submenus**:
  - Schedules → `/biometric/access/schedules/`;
  - Access levels → `/biometric/access/levels/`;
  - Validity dates → `/biometric/access/validity/`.

  Reloading a step now stays on that step, which fixes the earlier note about
  `?tab=` being dropped.
- **Attendance submenus**: Biometric Devices is still there, and Access Control is no
  longer listed.
- **Demo inventory**: `base/demo_data/inventory.py` lists `biometric.AccessSchedule`
  and `biometric.AccessLevel`, because `base` checks that every `SIDEBARS` app is
  inventoried.
- **Tests**: biometric, employee, attendance and base give 901 tests, all OK.
  `manage.py check` reports no issues.
