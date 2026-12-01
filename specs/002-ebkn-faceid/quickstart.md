# Quickstart: validate the EBKN FaceID integration

## Prerequisites

- Branch `002-ebkn-faceid`. The stack is running with the new `ebkn` service:

  ```bash
  docker compose up -d --build
  ```

  Check with `docker compose ps`: `ebkn` is healthy, and port 8770 is published in
  development.
- Run the migrations:

  ```bash
  docker exec -w /app nano-hr-soft-web-1 python manage.py migrate biometric
  ```

- One real EBKN terminal (FID M50/F500) on the same LAN, plus its admin PIN.
- For the Q4/Q5 steps: two test employees with attendance face photos (frontal, good
  light).

## 1. Automated checks (no hardware)

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \
  python manage.py test biometric attendance --noinput
```

These cover:

- the codec round-trip and the XXE refusal;
- the session rules: unknown serial, pending, re-register → pending, blocked, token
  mismatch;
- TimeLog storage, ack after store, duplicate (100 repeats → 1 effect, SC-003),
  unmatched, snapshot;
- every direction mode;
- the sync queue end state after several offline edits (FR-016);
- face prepared to ≤ 32 KB; a rejected face is not retried;
- snapshot access through `/media/` (allowed and refused users);
- retention cleanup;
- the simulator-driven integration test against a real gateway on a random port.

Then run the formatting gates (versions as in CI): ruff, Black, isort on the changed
files.

## 2. Simulator smoke test (no hardware)

```bash
docker exec -w /app nano-hr-soft-web-1 python -m biometric.ebkn.simulator \
  --url ws://ebkn:8770/ --serial SIM-0001 --punch 1001
```

1. Expected: the terminal list shows `SIM-0001` under *unknown terminals*. Add it; it
   becomes *pending*.
2. Approve it, run the simulator again with `--punch`, and check that the log appears.
   If user 1001 is mapped, attendance appears too.
3. Remove `SIM-0001` from the device list afterwards.

## 3. Live terminal

| Step | Do | Expect |
|---|---|---|
| Q1 Connect | On the terminal, set Server URL to `ws://<host-LAN-IP>:8770/` | It appears as unknown, then pending after **Add**. Recognitions are not recorded. |
| Q2 Approve | Approve in the app | Status becomes online within 10 s. The clock and its drift are shown. |
| Q3 Time | **Sync time** | Terminal clock matches the server, ±5 s. |
| Q4 Push | Assign the two test employees (one with a Vietnamese name with diacritics) | Both exist on the terminal. **The name renders correctly** (research R10). The face is accepted, or the reason is shown. |
| Q5 Recognise | Each employee faces the terminal | Check-in appears within 10 s (SC-001), with the snapshot on the attendance entry. |
| Q6 Offline | Unplug the terminal's network, recognise 3 times, deactivate one employee in the app, then reconnect | 3 logs recorded once, in order (SC-002). The deactivated employee is removed from the terminal within 5 min (SC-006). |
| Q7 Re-fetch | **Fetch logs** for today | Reports N known and 0 new. No duplicates. |
| Q8 Block | **Block** the terminal | It disconnects at once, and new recognitions are not recorded. Unblock and approve again afterwards. |

## 4. Production wiring check

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml config | grep -A3 'ebkn'
```

Expected: no published port for `ebkn`, and nginx has `location /ebkn/` with the
upgrade headers. The terminal connects with `wss://<domain>/ebkn/`.
