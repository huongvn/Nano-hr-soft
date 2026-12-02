# Live checks: 002-ebkn-faceid

## T038 load sanity (2026-12-02)

Run on the development laptop (MSI Bravo 15) with the owner's consent and a thermal
cutoff of 95 °C, which the owner set.

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= -e EBKN_LOAD_MAX_C=95 \
  nano-hr-soft-web-1 python manage.py test biometric.tests.load_ebkn --keepdb --noinput
```

| Measure | Result |
|---|---|
| Terminals × recognitions | 20 × 60 = 1200 sent; 1200 stored, 1200 applied |
| Send → attendance applied | p50 2.0 s · **p99 2.9 s** · max 3.2 s (SC-001 target ≤ 10 s: met) |
| Wall time | 82 s for a nominal 60 s |
| CPU temperature | max 90 °C; no cutoff |

- **SC-001 / SC-009: met for latency.** With 20 terminals connected, 99% of
  recognitions reached attendance within 2.9 s.
- **Throughput limit.**
  - The terminals could not hold one recognition per second each. The run took 82 s,
    so about 0.73 per second each, or about 15 per second for the whole gateway.
  - The cause is that every database operation of the gateway runs on one thread
    (`sync_to_async(thread_sensitive=True)`), so the store and apply steps are
    serialised.
  - Real use is a few recognitions per employee per day, far below this. Raise it
    only if a site needs sustained bursts: for example, apply on a small thread pool
    with its own connections.
- **First attempt.** It stopped itself at the earlier 85 °C cutoff after 2 s. The
  laptop runs hot (75–80 °C when idle).

## Quickstart §2: simulator against the running `ebkn` service (2026-12-02)

The `ebkn` image was built (peak 90 °C, under the 95 °C cutoff) and the service
started. It is healthy, listening on `0.0.0.0:8770`.

| Step | Result |
|---|---|
| Unknown serial `fhui-SIM-0001` registers | `Register: Fail`, and it is listed as an unknown terminal |
| Added, not approved | `Register: OK` → `Login: FailAccessDenied`; KeepAlive answered; 0 logs stored |
| Approved, recognise unmapped user 999 | `Login: OK`; `TimeLog ack: OK`; stored as an unmatched log (`employee NULL`, not applied); terminal clock read; last IP recorded |
| Cleanup | The test device, terminal, log and token file were deleted |

## Live terminal E2025040033 (F500), 2026-12-02

The terminal was on the LAN at 192.168.1.147, with the server at
`ws://<laptop>:8770/`.

| Step | Result |
|---|---|
| Q1 Connect | It appeared as an unknown terminal (F500), was added, and showed **Waiting for approval**. |
| Q2 Approve | Online within seconds. The terminal clock was read: **+3599 s** (one hour fast), flagged. |
| Q3 Sync time | The clock was set to server local time; drift afterwards **−1 s**. |
| Fetch logs (today) | Ran: `{"new": 0, "known": 0}` (no recognitions yet). |
| Q5 Recognise | User 3, `FACE`, `AttendStat=DutyOff` (no space; normalised). Received **1.5–2 s** after the recognition. Stored as unmatched, then mapped to an employee and applied. LogIDs increase (0, 1, 2, 3), so duplicate detection is safe. |
| Push on mapping | Mapping user 3 pushed the app's name (SetUserData Set). The face already enrolled on the terminal **kept working** afterwards. |
| FR-007a First in, last out | After switching the direction, one scan merged the day's three spans (left by the earlier "In" mode) into **one: 13:52:19 → 14:45:17**. The middle scans stay as logs. |
| Snapshots | The terminal sent none (`Photo` is not enabled in its menu). Still to check with the option on. |

Found and fixed during the session:

- The Unmatched logs popup hid the **Map** button: the table was too wide for
  550 px, so it is now a card per user.
- The employee label repeated the badge ("(ADMIN01) (ADMIN01)").
- The app ran on `Asia/Kolkata`; it was moved to `Asia/Ho_Chi_Minh`.
- One terminal for both in and out needed a new direction, **First in, last out**
  (FR-007a, T042–T045).

**Q4 passed** (2026-12-02):

- Nguyễn Văn Hưởng (badge `PEP123`, not numeric) got terminal user ID 1.
- **The name shows with every diacritic on the terminal**: base64 of UTF-16 LE is
  right for this firmware (R10).
- The face came from the attendance face photo: `Face accepted`. He was recognised
  without enrolling at the device, and again after being removed and re-assigned.

**Q6 passed** (2026-12-02):

- **Offline detection.** With the power pulled, no close frame arrives; the card
  showed **Offline 84 s** after the last message (FR-012/SC-007: ≤ 2 min).
- **Outage.** The gateway was stopped while the terminal was powered on. The
  employee scanned 3 times within seconds and was renamed in the app (1 queued
  change).
- **Gateway restarted at 16:33:49.** The terminal reconnected about 12 s later.
  - The buffered log (16:32:27) arrived at 16:34:01 and was applied once.
  - The queued rename was pushed (`synced`), and the queue emptied.
- Only 1 of the 3 quick scans produced a log. The terminal itself drops repeat
  verifications of the same person within a short time (its re-verify setting). Q7
  confirms that nothing was lost.

**Q7 passed.** Fetch logs for 2026-12-02 returned `{"new": 0, "known": 9}` in
3.4 s: the terminal holds exactly the 9 logs the app already has, with no
duplicates.

The rename made while the terminal was unreachable shows on the terminal (Q6
push part confirmed by the owner).

**Q8 passed.**

- **Block** at 16:36:19 (recorded, by admin). The card showed Blocked/Offline at
  once.
- The terminal's reconnect at 16:36:30 was refused, and no logs were accepted while
  blocked.
- After Unblock → Approve, it was online again.
- Fetch logs afterwards: `{"new": 0, "known": 10}`. The terminal and the app hold
  the same 10 logs.

**Data correction (owner-approved, 2026-12-02).** EbknLog pk 6 (terminal
E2025040033, LogID 4, user 1, Nguyễn Văn Hưởng) was recorded at 17:09:47 while
the terminal ran on UTC+8 (see T046). It was moved to **16:09:47** (−1 h), and the
day recomputed in first-in/last-out mode: **in 16:09:47, out 16:35:45**. The fix
showed that first-in/last-out also counted the times already on the activity, so a
corrected log could not shrink the span. It now uses the logs only, with a
regression test.

**Snapshots (US4): not checked on the live terminal.** The owner does not need
recognition photos. With the terminal as configured, no `LogImage` arrived. The
store, show, access and retention paths stay covered by `test_ebkn_snapshots`.

**T049 passed.**

- At 16:16:49, "Time zone" set NTPServer Value2 from 480 to **420** (UTC+7),
  recorded by admin, and synced the clock (drift −1 s).
- Watched every minute for 75 min, across at least one of the terminal's 60-minute
  NTP syncs: worst |drift| **2 s**; at 17:32 it was −2 s, online.
- The one-hour jump seen after the first Sync time does not come back.

All live-terminal steps are done. Snapshots were not checked, by the owner's choice.

## T046: terminal settings read (2026-12-02)

`GetDeviceInfoExt` on E2025040033 (model `CP-K11-1000`, device name `M81`):

| ParamName | Value1 | Value2 | Value3 |
|---|---|---|---|
| NTPServer | `1.cn.pool.ntp.org` | **`480`** | `60` |
| WebServerUrl | `ws://192.168.1.223:8770/` | | |
| DeviceName | `M81` | | |

`NTPServer` layout, from these values:

- Value1 is the NTP server.
- **Value2 is the UTC offset in minutes**: 480 = UTC+8.
- Value3 is most likely the sync interval in minutes.

This explains the drift. Sync time set the clock right at 13:47, and the terminal's
own NTP sync, within the hour, moved it back to UTC+8: one hour fast for Vietnam.
The fix is to set Value2 to the install's offset (420 for Asia/Ho_Chi_Minh) and keep
the other values (T047).

## Open before release

- **Time zone.** Resolved on this install on 2026-12-02. `.env` now sets
  `TIME_ZONE=Asia/Ho_Chi_Minh`, and web, scheduler and ebkn were restarted. All
  three report Vietnam time, and the gateway formats terminal time as local UTC+7.
  `.env.dist` now ships `TIME_ZONE=Asia/Ho_Chi_Minh` as well (it was the upstream
  `Asia/Kolkata`), so new installs start on Vietnam time.
- **T041.** Quickstart §3 Q1–Q8 with a real terminal, including the Vietnamese name
  rendering (R10) and SC-005 timing (50 employees, face acceptance ≥ 95%).
