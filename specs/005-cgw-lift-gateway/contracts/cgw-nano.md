# Contract: Nano's side of `/cgw/`

This is the normative CGW ↔ Nano contract v1.0, as Nano implements it:
`../canopi-timekeeper-gw/docs/integration-nano-hr-soft.md` (cited below as §n). This
page lists what Nano sends and accepts, and how it reacts. A change to the shared
contract needs a new version on both sides.

## Connection (§1)

| Item | Nano |
|---|---|
| Path | `/cgw/` on the `ebkn` service (nginx `location /cgw/`, `proxy_read_timeout 120s`) |
| Frame | One UTF-8 XML document, at most `HORILLA_EBKN_MAX_MESSAGE_BYTES` (2 MiB); DTD and entities refused |
| Register | Unknown serial → `Result=Fail`, plus an unknown attempt (`terminal_type=CGW`). Known and pending → token + `OK` (still pending). Approved and registering again → pending + token + `OK`. Blocked → `Fail` |
| Login | `OK` (trusted only when approved), `FailUnknownToken` (no or wrong token), `FailAccessDenied` (blocked) |
| KeepAlive | `<Response>KeepAlive</Response><Result>OK</Result><DevTime>…</DevTime><ServerTime>…</ServerTime>` |
| Several sockets for one serial | The newest wins; the older socket is closed |

## Routing inbound frames (§2.2)

| `DeviceSerialNo` | Handled by |
|---|---|
| The CGW's own serial | the gateway session: `KeepAlive`, `GwStatus`, `GwAlert`, responses to `GetGwStatus`, `SetGwConfig` and `RebootGw` |
| A FaceID child's serial | the child connection → the 002 handlers (`TimeLog_v2`, `TimeLog`, `AdminLog*`, responses) |
| A `LIFT-…` serial | the lift handlers (`LiftLog`, `LiftOpen`, responses) |
| `ChildStatus` (whatever the serial) | the gateway session: creates or updates the child, then ACKs |
| An unknown serial on a data event | no ACK; logged |

## Events Nano acknowledges (§2.4, §3.1, §4.3–4.4, §5.1–5.3)

| Event | Stored as | ACKed while the child is not approved? | Duplicate recognised by |
|---|---|---|---|
| `ChildStatus` | child row: state stays, online, last seen, firmware | **yes** | idempotent; an older `LastSeen` is ignored |
| `GwStatus` | `CgwGateway.status` | **yes** | idempotent; an older `Time` is ignored |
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
- **Every request to a child** carries that child's `DeviceSerialNo`. Only one is in
  flight per device, with a 10 s timeout.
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
