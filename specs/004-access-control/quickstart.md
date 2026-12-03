# Quickstart: Validating Access Control

## 1. Prerequisites

- **Stack**: `docker compose up -d` (web, db, redis, scheduler and ebkn).
- **Terminal**: the EBKN test terminal E2025040033 is approved and online, with the
  test employee "Nguyễn Văn Hưởng Test" enrolled and synced (002).
- **User**: a test admin with `biometric.manage_access_control`.

## 2. Automated tests

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \
  python manage.py test biometric --keepdb
```

They use the simulated terminal from 002 (`biometric/ebkn/simulator.py`) and cover:

- schedule validation;
- effective access (union, uncovered terminal, no level);
- the limits check;
- zone allocation, reuse and push order;
- the `SetUserData` fields;
- validity sources and the switch;
- the signals that mark users dirty;
- permissions;
- `InvalidTZ` never becoming attendance.

## 3. Live terminal check

Run it before relying on the feature. It records the facts in `live-check.md`.

1. **Read only**, through a temporary gateway command run by the operator:
   - `GetAccessTimeZone` 0 and 1, and `GetUserData` of the test user;
   - record the factory zones and the default `TimeSet` and `UserPeriod` values.
2. **One window**:
   - create a schedule allowing only the next 5 minutes, a level with the terminal,
     and assign it to the test employee;
   - within 1 minute, the access view shows "in sync";
   - scan inside the window: let through, and attendance is recorded;
   - scan after it: refused; an `InvalidTZ` log may be stored, but no attendance.
3. **End minute**: scan in the minute the window ends. Record whether it was accepted,
   to fix the inclusive/exclusive rule in `contracts/ebkn-access.md`.
4. **Union and uncovered terminal**:
   - add a second level with another window: both windows work;
   - remove both levels: the employee is unrestricted again within 1 minute.
5. **Validity**:
   - switch validity on (the review lists anyone outside their dates);
   - set an override ending yesterday: the scan is refused;
   - remove the override: the scan is accepted.
6. **Offline**:
   - unplug the terminal's network and change the schedule: the card shows
     "N waiting";
   - reconnect: the card shows "in sync" within 1 minute, and the new window applies.
7. **Clean up**: delete the test schedule and levels, and switch validity off if it was
   off before.

## 4. Limits

- Assign levels that give one employee 6 windows on Monday: the save is refused and
  names the employee, the terminal and the limit.
- Create 49 distinct schedules on one terminal with the 002 simulator: the 49th
  save is refused (max 48).
