# Data Model: Access Control

All models live in the `biometric` app and ship as migration `0008_access_control`.
The migration depends only on `biometric` 0007 and on the `base` and `employee`
migrations it already uses. It does not depend on any optional app (Principle IV).

## Conventions

- **Minutes** are minutes of the day, 0–1440. A window is `[start, end)`: `start` is
  inclusive, `end` exclusive, and `end > start`. The EBKN encoder converts this to the
  terminal's form (research R1).
- **Weekday keys** are `"0"`–`"6"` for Monday to Sunday (Python's `weekday()`). Only
  the EBKN encoder knows that the terminal counts Sunday to Saturday.

## AccessSchedule (`HorillaModel`)

A named weekly pattern. Vendor-neutral (FR-001–FR-003).

| Field | Type | Rules |
|---|---|---|
| `name` | Char(100) | required; unique per company |
| `company_id` | FK `base.Company`, null | scoping (`HorillaCompanyManager`) |
| `windows` | JSON | `{"0": [[420, 1140]], …, "6": []}`; all 7 keys present |

**Validation** (form and `clean()`):

- every window is a pair of integers with `0 ≤ start < end ≤ 1440`;
- at most 5 windows per day;
- windows on one day do not overlap (touching, as in 12:00–13:00 then 13:00–…, is
  allowed);
- windows are stored sorted by start time.

If every day is empty, the form shows a warning that must be confirmed: the
schedule means "never" (spec, Edge Cases).

## AccessLevel (`HorillaModel`)

| Field | Type | Rules |
|---|---|---|
| `name` | Char(100) | required; unique per company |
| `company_id` | FK `base.Company`, null | scoping |
| `schedule` | FK `AccessSchedule`, **PROTECT** | required (FR-019: a schedule in use cannot be deleted) |
| `devices` | M2M `BiometricDevices` | at least one; choices limited to EBKN devices the user may see |

`Meta.permissions = [("manage_access_control", "Can manage access control")]`.

## AccessAssignment (`HorillaModel`)

Links one level to exactly one target.

| Field | Type | Rules |
|---|---|---|
| `level` | FK `AccessLevel`, CASCADE | required |
| `employee` | FK `employee.Employee`, null, CASCADE | |
| `department` | FK `base.Department`, null, CASCADE | |
| `company` | FK `base.Company`, null, CASCADE | |

**Constraints**:

- exactly one of `employee`, `department` and `company` is set
  (`CheckConstraint`);
- at most one row per level and target (three conditional `UniqueConstraint`s).

**Coverage**: an active employee is covered by an assignment when either:

- `employee` is that employee; or
- their `EmployeeWorkInformation.department_id` or `company_id` matches the
  assignment's.

Coverage is computed live, not stored. Moving an employee changes their coverage
at once (FR-005).

## AccessValidityOverride (`HorillaModel`)

| Field | Type | Rules |
|---|---|---|
| `employee` | OneToOne `employee.Employee`, CASCADE | |
| `valid_from` | Date, null | empty = no start limit |
| `valid_to` | Date, null | empty = no end limit; `valid_to ≥ valid_from` when both are set |

## AccessControlSetting (`HorillaModel`)

One row per company (FR-011a).

| Field | Type | Rules |
|---|---|---|
| `company_id` | OneToOne `base.Company` | |
| `validity_enabled` | Bool, default False | validity dates are sent to the terminals only when True |

`modified_by` and the auditlog history record who switched it and when.

## EbknAccessZone

The zones held by one terminal (research R1). It is not a `HorillaModel`: it is
gateway bookkeeping, like `EbknUserSync`.

| Field | Type | Rules |
|---|---|---|
| `terminal` | FK `EbknTerminal`, CASCADE | |
| `number` | PositiveSmallInt | 0–49; unique per terminal |
| `key` | Char(64) | hash of `sections`; unique per terminal |
| `sections` | JSON | 7 pairs `[start, end]` in terminal order (Sunday first), terminal units |
| `reserved` | Bool | True for 0 ("any time") and 1 ("never") |
| `pushed` | Bool, default False | True once the terminal answered OK for these sections |
| `in_use` | Bool, default True | False once no user on the terminal needs it; the number is free again |
| `last_error` | Text | the last `SetAccessTimeZone` failure |
| `updated_at` | DateTime, auto | |

**State**: `allocated (pushed = False)` → `pushed` → `released (in_use = False)`. A
released zone is reused when a new pattern needs a number. The reserved rows are
created when the terminal is approved, or on its first drain after the upgrade.

## EbknUserState (from 002, extended)

| New field | Type | Use |
|---|---|---|
| `time_sets` | JSON, default `[]` | the 5 zone numbers last accepted by the terminal |
| `period` | JSON, default `{}` | `{"used": bool, "from": "YYYY-MM-DD"\|null, "to": …}` last accepted |

SC-006 compares these fields with what the access view computes. "In sync" means
there is no queue row and the computed access equals the stored values.

## Derived: EffectiveAccess

This is not stored. It comes from `biometric/access.py` (research R2).

```text
EffectiveAccess(employee, device):
  unrestricted: bool
  windows: {weekday: [(start, end), …]}   # merged; empty when unrestricted
  levels: [(level, source)]               # source: employee | department | company
  valid_from, valid_to, validity_source   # override | work_info | off
  status: in_sync | waiting | failed(reason)
```

## Relationships

```text
AccessSchedule 1 ── * AccessLevel * ── * BiometricDevices (EBKN)
AccessLevel 1 ── * AccessAssignment ──> Employee | Department | Company
Employee 1 ── 0..1 AccessValidityOverride
Company 1 ── 0..1 AccessControlSetting
EbknTerminal 1 ── * EbknAccessZone
BiometricEmployees (002 mapping) 1 ── 0..1 EbknUserState (+ time_sets, period)
```
