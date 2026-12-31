# Contract: Nano's side of `/cgw/`

This is the normative CGW ↔ Nano contract v1.0, as Nano implements it:
`../canopi-timekeeper-gw/docs/integration-nano-hr-soft.md` (cited below as §n). This
page lists what Nano sends and accepts, and how it reacts. A change to the shared
contract needs a new version on both sides.

**Status**: v1.0 unchanged since 2026-12-07. Re-checked 2026-12-08 against the gateway
repository (T9/T10/T12/T13/T16 done): no message, field or ACK rule changed. The only
edits in the gateway document are the TLS/CA note and the implementation appendix, which
are gateway-side.

## Connection (§1)

| Item | Nano |
|---|---|
| Path | `/cgw/` on the `ebkn` service (nginx `location /cgw/`, `proxy_read_timeout 120s`) |
| TLS | Nano serves it like `/ebkn/`; the gateway verifies Nano's certificate and takes its CA bundle/private CA as PEM from the gateway portal (step 2). Nano MUST NOT expect certificate checks to be skipped; the gateway waits for SNTP (≤ 60 s) before connecting |
| Frame | One UTF-8 XML document, at most `HORILLA_EBKN_MAX_MESSAGE_BYTES` (2 MiB); DTD and entities refused |
| Register | Unknown serial → `Result=Fail`, plus an unknown attempt (`terminal_type=CGW`). Known and pending → token + `OK` (still pending). Approved and registering again → pending + token + `OK`. Blocked → `Fail` |
| Login | `OK` (trusted only when approved), `FailUnknownToken` (no or wrong token), `FailAccessDenied` (blocked) |
| KeepAlive | Sent by the gateway every 30 s; answer `<Response>KeepAlive</Response><Result>OK</Result><DevTime>…</DevTime><ServerTime>…</ServerTime>` |
| Several sockets for one serial | The newest wins; the older socket is closed |
| `CloudId` | Optional on Register; ignored by Nano |

## Routing inbound frames (§2.2)

| `DeviceSerialNo` | Handled by |
|---|---|
| The CGW's own serial | the gateway session: `KeepAlive`, `GwStatus`, `GwAlert`, responses to `GetGwStatus`, `SetGwConfig` and `RebootGw` |
| A FaceID child's serial | the child connection → the 002 handlers (`TimeLog_v2`, `TimeLog`, `AdminLog*`, responses) |
| A `LIFT-…` serial | the lift handlers (`LiftLog`, `LiftOpen`, responses) |
| `ChildStatus` (whatever the serial) | the gateway session: creates or updates the child, then ACKs |
| No `DeviceSerialNo` | by command name, as the gateway does: a lift API → the lift board; a gateway command → the gateway; otherwise → the device with a request outstanding |
| An unknown serial on a data event | no ACK; logged |

## Events Nano acknowledges (§2.4, §3.1, §4.3–4.4, §5.1–5.3)

| Event | Stored as | ACKed while the child is not approved? | Duplicate recognised by |
|---|---|---|---|
| `ChildStatus` | child row: state stays, online, last seen, firmware, and the optional `Reason` (`timeout`, `disconnected`, …) shown with the state | **yes** | idempotent; an older `LastSeen` is ignored |
| `GwStatus` | `CgwGateway.status` (all §5.2 fields, including `HeapMin`, `PsramFree`, `MirrorUsers`, `TimeModel`) | **yes** | idempotent; an older `Time` is ignored |
| `GwAlert` | `GwAlert` | **yes** | `(gateway, TransID)` |
| `TimeLog_v2` / `TimeLog` | `EbknLog` → attendance (002) | no | `(terminal, LogID)` |
| `AdminLog_v2` / `AdminLog` | ACK only (002) | no | – |
| `LiftOpen` | `LiftEvent(kind=open)` | no | `(board, TransID)` |
| `LiftLog` | `LiftEvent(kind=log)` | no | `(board, TransID)` |

**The ACK**:

```xml
<Response>{event name}</Response>
<DeviceSerialNo>{same serial}</DeviceSerialNo>
<TransID>{same}</TransID>
<Result>OK</Result>
```

- An event without a `TransID` gets an ACK without that tag.
- A duplicate is still answered `OK`.
- When storing fails, the answer is `Result=Fail`, and the CGW resends.

## Requests Nano sends

| To | Request | When |
|---|---|---|
| FaceID child | Every 002/004 request (`SetUserData`, `SetUserPhoto`, `EnrollFaceByPhoto`, `SetAccessTimeZone`, `GetFirstGlog`/`GetNextGlog`, `GetTime`/`SetTime`, `GetDeviceInfoExt`/`SetDeviceInfoExt`, `GetAccessTimeZone`, `GetUserData`, `GetFirstUserData`/`GetNextUserData`) | as in 002/004 |
| Lift board | `setUserPower` | the floor push and removal (R7) |
| Lift board | `getDeviceInfo`, `getConfig`, `getLogCount` | the board page's "Refresh" |
| Lift board | `getUserPower` | the board page's "Read entries", to compare |
| CGW | `GetGwStatus`, `SetGwConfig`, `RebootGw` | the gateway page's actions |

- **Never sent**: `Register`, `Login` or `KeepAlive` to a child; `setPassword`,
  `setLogCallBack`, `resetDevice`, `deleteAllUserPower`, `deleteAllUserManager`,
  `setTime` (to the board), `FirmwareUpgradeHttp`.
  - `FirmwareUpgradeHttp` exists on the gateway but answers `Fail`/`NotImplemented`
    until gateway task T17, so the app must not offer it (FR-018) and must treat a
    failure as a plain refusal if one ever arrives.
- **Every request to a child** carries that child's `DeviceSerialNo`. Only one is in
  flight per device, with a 10 s timeout.
- **Real-board behaviour** (gateway findings): dates are rounded down to the hour;
  `setUserPower` with the same `cardSN` replaces the whole entry; the board returns
  `cardSN` as a number and omits `timeGroup`/`Name`; `getUserPower` pages from
  `index=0` and ends with `message=complete`; `restartDevice` answers after ~4.9 s.
- **A child `Response`** is matched by name **and** `DeviceSerialNo`.
- **These answers are failures**:
  - `Result=Fail` with `Reason=DeviceOffline|Timeout|UnknownDevice`;
  - `GwResult` not `OK`;
  - `GwResult=OK` with `result=false`.

  The row stays queued, with the reason.

## `setUserPower` built by Nano

```xml
<?xml version="1.0"?>
<Message>
<Request>setUserPower</Request>
<DeviceSerialNo>LIFT-DE6268C1E3316E21</DeviceSerialNo>
<TerminalType>CLIFT</TerminalType>
<powerList>
  <opType>1</opType><cardSN>1001</cardSN><Name>Nguyen Van Huong</Name><password></password>
  <isSuper>0</isSuper><beginExpDate>2026-12-01 00:00:00</beginExpDate>
  <endExpDate>2099-12-31 23:00:00</endExpDate><passTimes>0</passTimes><timeGroup>0</timeGroup>
  <accNo>0</accNo><isManager>0</isManager>
  <doorPower><doorId>1</doorId></doorPower><doorPower><doorId>5</doorId></doorPower>
</powerList>
</Message>
```

- **Removal**: `<powerList><opType>0</opType><cardSN>1001</cardSN></powerList>`.
- **Names** are sent as text, escaped; the board accepts `Name` as text (findings).
- **Dates**: the board rounds them down to the hour, so Nano sends whole hours. The
  end is the day after `valid_to`, at 00:00:00.

## `SetGwConfig` built by Nano (§5.5)

Only the fields the user changed are sent:

| Field | Allowed values |
|---|---|
| `LiftTrigger` | `wiegand` or `remote_open` |
| `LiftMode` | `enable` or `direct` |
| `WiegandD0Gpio`, `WiegandD1Gpio` | integers, not 33–37 |
| `AllowedActions` | a comma list of `FACE`, `FP` and `Card` |

The gateway's `Result` and `Reason` are shown as received.

## `LiftOpen` results (§4.4)

| Field | Values |
|---|---|
| `Result` | `OK`, `Denied`, `Unknown`, `Fail` |
| `Reason` | `board_no_log`, `multiple_floors`, `board_error`, `no_access`, `expired`, `pass_times`, `group_forbidden`, `outside_schedule`, `holiday`, `no_clock`, `time_model_missing`, `not_face` |
| `Trigger` | `wiegand` (the reader wire) or `remote_open` (the gateway decides from its copy of the permissions) |
| `FloorsOpened` | one tag per floor; empty when refused |
| `LatencyMs` | recognition → result, in ms |

With `wiegand`, the result comes from the board log matched by `cardSN`; no log within
3 s gives `Unknown` + `board_no_log`. Nano stores all of it and never re-derives it.

## Gateway implementation status (2026-12-08)

| Item | Gateway |
|---|---|
| Register/Login/KeepAlive, token in NVS, reconnect | done (T9) |
| `ChildStatus` / `GwStatus` (60 s), lift online | done (T9/T10) |
| `LiftLog` callback, ACK byte-exact, stored before ACK | done (T10) |
| `LiftOpen` (wiegand and remote_open) | done (T12) |
| `GwAlert` (basic) | done (T13) |
| `GetGwStatus` (all §5.2 fields) | done (T13) |
| `SetGwConfig` (stored in NVS) | done (T13) |
| `RebootGw` (answers, then reboots) | done (T13, not yet exercised on hardware) |
| `FirmwareUpgradeHttp` | not implemented; answers `Fail`/`NotImplemented` (T17) |
| Portal (WiFi, cloud URL + CA PEM, lift board, FID) | done (T16) |
| Offline queue and ordered replay | T14 (still open) |

Nano must not depend on the open items: no firmware upgrade action (FR-018), and
offline replay is already treated as "arrives once, in order".
