# Contract: What the gateway sends to an EBKN terminal

This extends `specs/002-ebkn-faceid/contracts/terminal-protocol.md`. It sends the same
messages as 002, one request at a time under the terminal's lock, with two
differences:

1. `SetAccessTimeZone` is now used;
2. `SetUserData Set` carries the access fields.

## Zone push

Zones are pushed in the drain, before any user that needs them (research R1).

```xml
<Message>
  <Request>SetAccessTimeZone</Request>
  <TimeZoneNo>7</TimeZoneNo>
  <TimeSection_0>0, 0</TimeSection_0>        <!-- Sunday: closed -->
  <TimeSection_1>420, 1140</TimeSection_1>   <!-- Monday 07:00–19:00 -->
  …
  <TimeSection_6>420, 720</TimeSection_6>    <!-- Saturday 07:00–12:00 -->
</Message>
```

- **Reply `Result=OK`**: the zone is marked `pushed`.
- **Any other reply**: `last_error` is set. The users that need the zone are **not**
  pushed: they keep their previous access on the terminal, and the terminal shows
  "failed".
- **Reserved zones**:
  - zone 0 = `0, 1439` on every day ("any time");
  - zone 1 = `0, 0` on every day ("never").
- **Converting app windows to terminal sections**: app windows are `[start, end)` in
  minutes, and terminal sections are `start, end`.
  - An end of 1440 is sent as 1439.
  - Every other end is sent as `end − 1`. **Confirmed live on 2026-12-03**: the
    terminal's end is inclusive. A scan in the last minute (10:35, section
    `628, 635`) was let through (`live-check.md`).

## User push (`SetUserData Type=Set`)

These fields are added to the 002 message:

| Field | Value |
|---|---|
| `TimeSet1`…`TimeSet5` | Unrestricted: `0, 1, 1, 1, 1`. Limited with `k` slots: `z1 … zk`, then `1` up to `TimeSet5`. |
| `UserPeriod_Used` | `Yes` when validity is on for the company and at least one date is set; otherwise `No` |
| `UserPeriod_Start` | `(Y−2000)<<16 + M<<8 + D` of `valid_from`, or 2000-01-01 when open |
| `UserPeriod_End` | the same for `valid_to`, or 2099-12-31 when open |

`Enabled` stays as in 002: `Yes` for active employees. Inactive employees are deleted
from the terminal, as in 002.

## Logs

A log with `Action=InvalidTZ` (outside a window or the dates) or `VerifyFail` is
stored and never applied to attendance. 002 already does this
(`NON_ATTENDANCE_ACTIONS`). Whether the terminal sends refused scans depends on its
`UseFailLog` setting, which this feature does not change.
