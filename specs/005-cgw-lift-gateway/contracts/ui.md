# Contract: Screens

All screens:

- use the Canopi theme and the 004 patterns: status pills (`_status.html`), steppers,
  and errors shown next to their fields;
- make every write a POST, scoped to the user's companies and recorded (`CgwCommand`
  or the auditlog).

**Permissions**:

- `manage` means `biometric.manage_access_control` (004);
- `view` means `biometric.view_biometricdevices`.

**Menu** (owner update 2026-12-07): a top-level **Devices** menu right after
Attendance, with **Biometric Devices** (moved from Attendance) and **Gateways**. Shown
when the user may see either; each submenu keeps its own check. Access Control keeps
Schedules, Access levels and Validity dates.

| Screen | Content and actions | Permission |
|---|---|---|
| Devices → **Gateways** (submenu) | **Gateway list**: name, serial, company, state pill, online pill, last seen, firmware, open-alert count. **Unknown gateways** panel: serials that tried to connect, with an **Add** action (serial and company prefilled). | view; writes need manage |
| **Gateway page** | **Header**: state; Approve, Block or Unblock; online and last seen. **Devices**: FaceID and lift rows, each with kind, serial, firmware, state, online pill, last seen and Approve/Block. The FaceID row links to its Biometric Devices card; the lift row links to the board page. **Status**: the latest `GwStatus` fields as labelled tiles (IP, signal, memory, queue, TLS, clock, lift trigger, lift mode, devices online), with their time. **Alerts**: open alerts with their code, meaning, detail and time, and an **Acknowledge** action; a link to acknowledged ones. **Actions**: Refresh status; **Lift settings** (form: trigger, mode, GPIOs, allowed actions; only changed fields are sent; shows the answer); **Restart gateway** (asks for confirmation). **History**: recent actions, with who and when. | view; actions need manage |
| **Lift board page** | **Header**: serial, state, online, firmware, gateway. **Floors** editor: rows of number (1–64), name and lobby mark; add and remove. **People on the board**: employee, terminal ID, floors (by name), validity window, sync pill (in sync, waiting, failed with reason) and Re-send. Actions: Refresh board info; Read entries (compares with the app). | view; edits need manage |
| **Lift history** of one lift controller (Gateways → gateway → Lift controller row, and the board page; URL `/biometric/cgw/board/<pk>/history/`) | A table of time, employee, kind (open or log), trigger, floors (names), result pill and reason (readable), with alarms highlighted. **Filters**: date range, employee, floor, result. | view |
| **Access level wizard** (004), step 2 "Terminals & floors" | Terminals (as before) plus **Floors**: a multi-select grouped by board ("Main lift – Floor 4 – Accounting"). The Review step lists the floors. A warning shows when the gateway is in direct mode and the level gives several non-lobby floors. | manage |
| **Employee access page** (004) | A new block per board: floors, validity window, sync pill, and the direct-mode warning when it applies | view |
| **Biometric Devices card** (002) for a FaceID terminal behind a gateway | A line "Via gateway CGW-…", with a link | existing |

## Readable texts

- **`LiftOpen.Reason`**:

  | Code | Shown as |
  |---|---|
  | `multiple_floors` | "Several floors in direct mode" |
  | `no_access` | "No floor access" |
  | `expired` | "Outside validity dates" |
  | `outside_schedule` | "Outside access hours" |
  | `board_no_log` | "Board did not confirm" |
  | `board_error` | "Board error" |
  | `pass_times` | "No passes left" |
  | `group_forbidden` | "Time group forbids" |
  | `holiday` | "Holiday" |
  | `no_clock` | "Clock not synchronised" |
  | `time_model_missing` | "Time model missing" |
  | `not_face` | "Not a face recognition" |

- **`GwAlert.Code`**:

  | Code | Shown as |
  |---|---|
  | `MirrorMismatch` | "Board permissions differ from the gateway's copy" |
  | `TimeModelMissing` | "Board time model missing" |
  | `CallbackUrlChanged` | "Board callback was changed and reset" |
  | `ClockNotSynced` | "Gateway clock not synchronised" |
  | `QueueNearFull` | "Gateway queue nearly full" |
  | `CrossCheck` | "Cross-check difference" |
  | `FidOffline` | "FaceID terminal offline" |
  | `BoardPasswordMismatch` | "Board password mismatch: fix it in the gateway portal" |

- **Alarm codes**:

  | Code | Shown as |
  |---|---|
  | 80 | "Unknown card or face" |
  | 83 | "Fire alarm" |
  | 95 | "Alarm" |
