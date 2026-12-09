# Data Model: Canopi Gateway

All models are in the `biometric` app, in migration `0009_cgw_lift` (v1.0), which
depends on `biometric 0008`. Migration `0010_lift_board_reads` adds the board read
fields of T056. No optional app is involved.

## CgwGateway (`HorillaModel`)

| Field | Type | Rules |
|---|---|---|
| `serial` | Char(32), unique | `CGW-` + 12 hex |
| `name` | Char(100) | defaults to the serial |
| `company_id` | FK `base.Company`, null | scoping; children inherit it |
| `state` | Char: `pending` / `approved` / `blocked` | same meaning as for `EbknTerminal` |
| `state_reason` | Char(255) | e.g. "Registered again" |
| `token_hash` | Char(64) | SHA-256 of the issued token |
| `connected` | Bool | live socket |
| `last_seen`, `last_ip` | DateTime, IP | |
| `firmware` | Char(64) | from `GwStatus.Firmware` |
| `status` | JSON `{}` | the latest `GwStatus` or `GetGwStatus` fields (§5.2) |
| `status_at` | DateTime, null | |
| `lift_mode` | Char: `enable` / `direct` / `""` | copied from `status.LiftMode`, for the direct-mode warning |

`Meta.permissions`: none new. The 004 `biometric.manage_access_control` governs writes
(FR-020).

## EbknTerminal (002, extended)

| New field | Type | Rules |
|---|---|---|
| `gateway` | FK `CgwGateway`, null, SET_NULL | set for a FaceID terminal behind a gateway |
| `online_via_gateway` | Bool, default False | from `ChildStatus.Online` |
| `child_firmware` | Char(64) | from `ChildStatus.Firmware` |

A terminal with a `gateway` is:

- excluded from the direct stale sweep;
- `connected` = gateway connected **and** `online_via_gateway`.

## LiftBoard (`HorillaModel`)

| Field | Type | Rules |
|---|---|---|
| `gateway` | FK `CgwGateway`, null, SET_NULL | the gateway that last reported it |
| `serial` | Char(40), unique | `LIFT-` + 16 hex |
| `device_key` | Char(16) | the hex part of the serial |
| `name` | Char(100) | defaults to the serial |
| `company_id` | FK `base.Company`, null | |
| `state` | `pending` / `approved` / `blocked` | |
| `state_reason` | Char(255) | the optional `ChildStatus.Reason` (`timeout`, `disconnected`); cleared on an online report (T057) |
| `online` | Bool | from `ChildStatus.Online` |
| `last_seen` | DateTime, null | |
| `firmware` | Char(64) | |
| `board_info` | JSON `{}`, migration `0010` | the board's `getDeviceInfo`, `getConfig` and `getLogCount` answers (T056) |
| `board_info_at` | DateTime, null | when the refresh ran |
| `board_entries` | JSON `[]`, migration `0010` | `getUserPower` answers, for comparing with the app |
| `entries_at` | DateTime, null | when the entries were read |

## LiftFloor

| Field | Type | Rules |
|---|---|---|
| `board` | FK `LiftBoard`, CASCADE | |
| `door_id` | PositiveSmallInt | 1–64; unique per board |
| `name` | Char(60) | required |
| `is_lobby` | Bool | at most one per board (form check); usually door 1 |

## AccessLevel (004, extended)

| New field | Type | Rules |
|---|---|---|
| `floors` | M2M `LiftFloor`, blank | the floors the level gives; may span several boards |

## LiftUserSync (queue, like EbknUserSync)

| Field | Type | Rules |
|---|---|---|
| `board` | FK `LiftBoard`, CASCADE | |
| `user_id` | Char(100) | the FaceID terminal user ID; it is `cardSN` |
| `employee` | FK Employee, null, SET_NULL | |
| `version` | PositiveInt, default 1 | re-marking bumps it; it is dequeued only if unchanged |
| `attempts` | PositiveInt | |
| `last_error` | Text | the `Reason`, or the board `message` |
| `updated_at` | DateTime, auto | |

Unique per `(board, user_id)`.

## LiftUserState

| Field | Type | Rules |
|---|---|---|
| `board` | FK `LiftBoard`, CASCADE | |
| `user_id` | Char(100) | unique per board |
| `employee` | FK Employee, null | |
| `floors` | JSON `[]` | the sorted `door_id`s last accepted |
| `begin`, `end` | Char(19) | as sent, `YYYY-MM-DD HH:MM:SS` |
| `present` | Bool | False after a successful removal |
| `result` | Char: `synced` / `failed` / `removed` | |
| `reason` | Char(255) | |
| `synced_at` | DateTime, null | |

## LiftEvent

| Field | Type | Rules |
|---|---|---|
| `board` | FK `LiftBoard`, CASCADE | |
| `kind` | Char: `open` / `log` | `LiftOpen` / `LiftLog` |
| `trans_id` | BigInt | unique per `(board, trans_id)` |
| `time` | DateTime | `Time` (open) / `passTime` (log), in local time |
| `user_id` | Char(100) | `UserID` (open) / `cardSN` (log, `"0"` = none) |
| `employee` | FK Employee, null | resolved through the FaceID child's mapping |
| `floors` | JSON `[]` | `FloorsOpened` (open), or the doors set in `doorIdInfo` (log) |
| `trigger` | Char(16) | `wiegand` / `remote_open` (open only) |
| `result` | Char(16) | `OK` / `Denied` / `Unknown` / `Fail` (open), or `passStatus` (log) |
| `reason` | Char(40) | the `LiftOpen.Reason` code |
| `alarm_code` | SmallInt, null | log only; 80 unknown card, 83 fire alarm, 95 alarm |
| `fid_log_id` | Char(32) | `FidLogID` (open) |
| `latency_ms` | Int, null | |
| `raw` | JSON | every field received |
| `created_at` | DateTime, auto | |

Indexes: `(board, time)` and `(employee, time)`.

## GwAlert

| Field | Type | Rules |
|---|---|---|
| `gateway` | FK `CgwGateway`, CASCADE | |
| `trans_id` | BigInt | unique per gateway |
| `code` | Char(40) | §5.3 |
| `detail` | Text | |
| `time` | DateTime | |
| `acknowledged_by` | FK User, null | |
| `acknowledged_at` | DateTime, null | open while null |

## CgwCommand (audit and queue, like EbknCommand)

| Field | Type | Rules |
|---|---|---|
| `gateway` | FK `CgwGateway`, CASCADE | |
| `kind` | `get_status` / `set_config` / `reboot` / `read_board` / `read_entries` / `approve` / `block` / `unblock` / `approve_child` / `block_child` / `unblock_child` | the last six are audit-only; `read_board` and `read_entries` are read-only board requests (T056) and point at the board through `args.board` |
| `args` | JSON | e.g. the changed config fields, or the child serial |
| `status` | `queued` / `running` / `done` / `failed` | |
| `result` | JSON | the gateway's answer, or the error |
| `requested_by` | FK User, null | |
| `created_at`, `finished_at` | DateTime | |

## Relationships

```text
CgwGateway 1 ── * EbknTerminal (gateway FK; the FaceID child) 1 ── 1 BiometricDevices
CgwGateway 1 ── * LiftBoard 1 ── * LiftFloor * ── * AccessLevel (004)
LiftBoard 1 ── * LiftUserSync / LiftUserState / LiftEvent
CgwGateway 1 ── * GwAlert, * CgwCommand
Employee ── BiometricEmployees(FaceID child) ── user_id = cardSN on the same gateway's LiftBoard
```

## State: device approval

The same three states apply to the gateway, the FaceID child and the lift child.

```text
(first seen) → pending ──approve──> approved ──block──> blocked ──unblock──> approved
approved ──(gateway Register again)──> pending          (gateway only, as in 002)
```
