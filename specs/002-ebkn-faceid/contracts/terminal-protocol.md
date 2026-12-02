# Contract: Terminal protocol (subset used)

Source: `WebSocket SDK Protocol.docx` (FID M50/F500). Every frame is one XML document,
`<?xml version="1.0"?><Message>…</Message>`.

- The terminal connects to the gateway: `ws://host:8770/` in development, and
  `wss://host/ebkn/` behind nginx in production.
- Times use `YYYY-M-D-THH:mm:ssZ` in terminal local time; the `Z` does not mean UTC
  (research R10).
- `T→S` means terminal to server, `S→T` server to terminal.

## Session

| Step | T→S | S→T | Gateway behaviour |
|---|---|---|---|
| 1 | `<Request>Register</Request><DeviceSerialNo>…</DeviceSerialNo><TerminalType>…</TerminalType>` | `<Response>Register</Response><DeviceSerialNo/><Token>uuid</Token><Result>OK</Result>` | Unknown serial: **Result Fail**, plus an `EbknUnknownAttempt` row. Blocked: **Fail**. Otherwise: issue a new token (store its SHA-256), set state `pending` with a reason if the terminal was approved (FR-004). |
| 2 | `<Request>Login</Request><DeviceSerialNo/><Token/>` | `<Result>OK \| FailUnknownToken \| FailAccessDenied</Result>` | `OK` only if state is `approved` and the hash matches. Pending gets `FailAccessDenied` and the socket is held so approval can complete live. |
| 3 | `<Event>KeepAlive</Event><DevTime>…</DevTime>` | `<Response>KeepAlive</Response><Result>OK</Result><ServerTime>…</ServerTime>` | Update `last_seen`, `device_clock`, `clock_checked_at`. |
| — | close | — | `connected=False`; pending requests fail and stay queued (spec edge case). |

The newest **proven** socket for a serial wins: the previous one is closed and its
in-flight request fails.

## Events (T→S), acknowledged after storing

| Event | Fields read | Ack |
|---|---|---|
| `TimeLog_v2` (also legacy `TimeLog`) | `LogID`, `UserID`, `Time`, `AttendStat`, `Action`, `TransID`, `Photo`, `LogImage` (base64 JPEG) | `<Response>TimeLog_v2</Response><TransID/><Result>OK</Result>`. `OK` is also sent for duplicates. `Fail` is sent only if storing failed, so the terminal re-sends. |
| `AdminLog_v2` (also `AdminLog`) | not stored | `<Response>` = event name, `TransID`, `OK` |

Field-name tolerance, ported from the reference: `LogID|LogId|ID`, `UserID|UserCode|UID`,
`Time|DateTime|Date`, `AttendStat|Status|State`, `TransID|TransId|TID`.

## Requests (S→T)

At most **one in flight per terminal**, with a timeout of `HORILLA_EBKN_REQUEST_TIMEOUT`
(default 10 s). The response is matched by `<Response>` name.

| Purpose | Request | Notes |
|---|---|---|
| Read clock | `GetTime` | |
| Set clock | `SetTime` `<Time>` | FR-013 |
| Re-fetch logs | `GetFirstGlog` `<BeginLogPos>0` `<StartTime>`, then `GetNextGlog` `<BeginLogPos>` = last `LogID`+1 until `Result != OK`; the gateway stops past the range end | Logs go through the same store/apply path with `source=refetch` (FR-011). |
| Create/update user | `SetUserData` `Type=Set`, `UserID` (numeric), `Name` (base64 UTF-16 LE, R10), `Privilege=User`, `Enabled`, `Depart=0`, `AllowNoCertificate=Yes` | FR-014/015 |
| Delete user | `SetUserData` `Type=Delete`, `UserID` | Any reply ends the attempt (reference). |
| Face | `SetUserPhoto` then `EnrollFaceByPhoto` (`PhotoSize` = binary bytes, `PhotoData` = base64 JPEG ≤ 32 KB) | Record the result in `EbknUserState.face`, plus `face_reason` when rejected (FR-017). |
| Import users | `GetFirstUserData`, then `GetNextUserData` until the end | FR-018 |

## Refused input

- An invalid serial (`^[A-Za-z0-9._-]{1,64}$` not matched).
- An XML DTD or entity declaration (`defusedxml`).
- A frame larger than `HORILLA_EBKN_MAX_MESSAGE_BYTES`.
- Any event before a successful Login.
