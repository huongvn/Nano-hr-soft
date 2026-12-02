# Data Model: EBKN FaceID Terminal Integration

All new models live in the `biometric` app. The two records an administrator edits,
`EbknTerminal` and `EmployeeFacePhoto`, extend `HorillaModel`. The machine-written
tables (`EbknLog`, `EbknUserSync`, `EbknUserState`, `EbknCommand`,
`EbknUnknownAttempt`) are plain `models.Model`: they are written by the gateway at
volume, through queryset updates, and carry no company scoping of their own. There are two schema migrations, `0003_ebkn_terminals` and
`0004_ebkn_sync_by_user_id`, and no data migration.

## Existing, extended

### BiometricDevices (existing)

- `BIO_DEVICE_TYPE` gains `("ebkn", _("EBKN FaceID"))`.
- The connection fields used by other brands (`machine_ip`, `port`, `zk_password`,
  API keys) stay empty for EBKN.
- `device_direction` gains `("first_last", _("First In / Last Out Device"))`
  (migration `0005`). It is valid for EBKN only (FR-007a); in / out / alternate /
  system are reused as is.
- `is_live` / `is_scheduler` do not apply: EBKN pushes, so the polling job skips it.

### BiometricEmployees (existing, reused as the terminal user mapping)

- `user_id` holds the terminal user ID. It is unique per device, enforced by a new
  conditional unique constraint, `(device_id, user_id)`.
- `employee_id` is the mapped employee.

## New

### EbknTerminal (one-to-one with BiometricDevices)

| Field | Type | Rules |
|---|---|---|
| device | OneToOne → BiometricDevices, `on_delete=CASCADE` | `machine_type == "ebkn"` |
| serial_no | Char(64), unique | must match `^[A-Za-z0-9._-]{1,64}$` (FR-002, R7) |
| state | Char choices: `pending` / `approved` / `blocked` | default `pending` |
| state_reason | Char(255), blank | e.g. "re-registered on 2026-12-03" (FR-004) |
| token_hash | Char(64), blank | SHA-256 hex of the issued token; never the token |
| connected | Bool | maintained by the gateway |
| last_seen | DateTime, null | updated on every message |
| last_ip | GenericIPAddress, null | |
| device_clock | DateTime, null | last `DevTime` from KeepAlive |
| clock_checked_at | DateTime, null | server time when `device_clock` was read |
| terminal_type | Char(64), blank | `TerminalType` from Register |
| firmware | Char(64), blank | from Register/GetFirmwareVersion |

**Derived values**:

- `clock_drift` = device_clock − clock_checked_at;
- `status` = blocked → pending → online (connected) → offline (FR-012);
- `queued_changes` = count of open `EbknUserSync` rows.

**State transitions**:

```
(added by admin) pending ──approve──▶ approved ──block──▶ blocked
                   ▲                     │                    │
                   └──── Register again ─┘                    └──unblock──▶ pending
```

Register always issues a new token and sets `pending` (FR-004). Login succeeds only in
`approved` with a matching `token_hash`.

### EbknLog (one recognition)

| Field | Type | Rules |
|---|---|---|
| terminal | FK → EbknTerminal, `PROTECT` | |
| log_id | Char(32), blank | terminal `LogID` |
| user_id | Char(100) | terminal user ID |
| punched_at | DateTime (aware, server TZ) | terminal-reported time |
| verify_mode | Char(32), blank | |
| attend_stat | Char(32), blank | |
| trans_id | Char(64), blank | for the acknowledgement only |
| source | Char choices `live` / `refetch` | |
| employee_id | FK → Employee, null, `SET_NULL` | resolved through BiometricEmployees; also the media_access owner |
| applied | Bool, default False | set once attendance is updated (R4) |
| apply_error | Text, blank | |
| snapshot | ImageField, null, `upload_to="biometric/ebknlog/snapshot/%Y/%m/"` | cleared by retention (FR-022) |
| created_at | (HorillaModel) | |

**Constraints (FR-009)**:

- `UniqueConstraint(terminal, log_id, condition=~Q(log_id=""))`;
- `UniqueConstraint(terminal, user_id, punched_at)`.

**Indexes**: `(employee_id, punched_at)`, `(applied, employee_id)`.

**Unmatched (FR-010)**: `employee_id IS NULL`. When an admin maps a user, the
unapplied logs of that (terminal, user_id) are re-resolved and applied.

### EbknUserSync (queue: "make this terminal user correct on this terminal")

| Field | Type | Rules |
|---|---|---|
| terminal | FK → EbknTerminal, CASCADE | |
| user_id | Char(100) | the terminal user ID: the queue key, as in the reference |
| employee | FK → Employee, null, SET_NULL | informational; the row outlives the employee |
| with_photo | Bool | the face photo changed |
| version | PositiveInt | bumped on each re-queue; dequeue only if unchanged (reference) |
| attempts | PositiveInt | |
| last_error | Text, blank | |
| updated_at | DateTime auto | |

**Constraint**: unique `(terminal, user_id)`. Re-marking updates the row and bumps
`version` (FR-016). It is keyed by the terminal user ID rather than the employee, so
that when the mapping or the employee is deleted the row still says which user to
delete on the terminal (migration `0004_ebkn_sync_by_user_id`).

The desired state is read when the row is processed:

- `user_id` is mapped on that terminal to an active employee → `SetUserData Set`,
  plus the face if `with_photo` and the photo changed;
- the photo was removed after a face was accepted → `Delete` then `Set`, since no
  request removes only a face;
- otherwise → `SetUserData Delete`.

### EbknUserState (per-terminal result, shown in the UI)

| Field | Type | Rules |
|---|---|---|
| mapping | OneToOne → BiometricEmployees, CASCADE | |
| synced_at | DateTime, null | |
| result | Char choices `synced` / `failed` / `deleted` | |
| face | Char choices `none` / `accepted` / `rejected` | |
| face_reason | Char(255), blank | terminal's reason (FR-017) |
| photo_digest | Char(64), blank | SHA-256 of the photo last sent. A rejected face is not retried until this digest changes. |

### EbknCommand (one-off admin action)

| Field | Type | Rules |
|---|---|---|
| terminal | FK → EbknTerminal, CASCADE | |
| kind | Char choices `sync_time` / `fetch_logs` / `import_users` / `approve` / `block` / `unblock` | the last three finish at once; they make this table the audit trail for every terminal action (FR-024) |
| args | JSON | e.g. `{"begin": "...", "end": "..."}` |
| status | Char choices `queued` / `running` / `done` / `failed` | |
| result | JSON | e.g. `{"new": 12, "known": 340}` or the imported user list |
| requested_by | FK → User, SET_NULL | audit (FR-024) |
| created_at / finished_at | DateTime | |

### EbknUnknownAttempt

| Field | Type | Rules |
|---|---|---|
| serial_no | Char(64), unique | validated |
| first_seen / last_seen | DateTime | |
| last_ip | GenericIPAddress | |
| attempts | PositiveInt | updated at most once a minute per serial (R7) |

### EmployeeFacePhoto (Q2 = B)

| Field | Type | Rules |
|---|---|---|
| employee | OneToOne → Employee, CASCADE | |
| photo | ImageField, `upload_to="biometric/employeefacephoto/photo/"` | JPEG/PNG input, prepared on send (R6) |
| updated_by | FK → User, SET_NULL | |

**Permission**: `manage_face_enrolment` (Meta.permissions). Saving or replacing the
photo marks `EbknUserSync(with_photo=True)` for every EBKN terminal the employee is
mapped to.

## Settings

| Setting | Default | Use |
|---|---|---|
| `HORILLA_EBKN_SNAPSHOT_DAYS` | 90 | snapshot retention (FR-022, Q1) |
| `HORILLA_EBKN_PORT` | 8770 | gateway listen port |
| `HORILLA_EBKN_MAX_MESSAGE_BYTES` | 2097152 | per-message cap (R7) |
| `HORILLA_EBKN_REQUEST_TIMEOUT` | 10 | seconds per terminal request (FR-023) |
