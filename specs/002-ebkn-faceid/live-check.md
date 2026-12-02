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

## Open before release

- **Time zone.** Resolved on this install on 2026-12-02. `.env` now sets
  `TIME_ZONE=Asia/Ho_Chi_Minh`, and web, scheduler and ebkn were restarted. All
  three report Vietnam time, and the gateway formats terminal time as local UTC+7.
  `.env.dist` now ships `TIME_ZONE=Asia/Ho_Chi_Minh` as well (it was the upstream
  `Asia/Kolkata`), so new installs start on Vietnam time.
- **T041.** Quickstart §3 Q1–Q8 with a real terminal, including the Vietnamese name
  rendering (R10) and SC-005 timing (50 employees, face acceptance ≥ 95%).
