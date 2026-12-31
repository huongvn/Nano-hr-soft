# Quickstart: Validating the Canopi Gateway Integration

## 1. Prerequisites

- **Stack**: `docker compose up -d`. After deploying, restart the `ebkn` service so it
  serves `/cgw/` too.
- **nginx**: `location /cgw/` is present (production overlay).
- **User**: a test admin with `biometric.manage_access_control`.

## 2. Automated tests

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \
  python manage.py test biometric --keepdb
```

They use the simulated gateway (`biometric/cgw/simulator.py`) and a scripted socket,
and cover:

- **Session and approvals**: Register, Login, KeepAlive; the newest connection wins;
  approving a gateway and each child.
- **Routing and ACKs**: routing by serial; ACK with and without `TransID`; duplicates;
  unapproved children (control events ACKed, data events held).
- **Attendance**: through the child connection, deduplicated, replayed in order. The
  002 suite is unchanged.
- **Floors**: the union of floors, the dates, `setUserPower` built exactly as in
  `contracts/cgw-nano.md`, removal, retry with the reason, and independence from face
  enrolment.
- **History and the gateway**: `LiftOpen`/`LiftLog` storage and filters;
  `GwStatus`/`GwAlert`/`GetGwStatus`/`SetGwConfig`/`RebootGw`.
- **Board reads**: `getDeviceInfo`/`getConfig`/`getLogCount` and paged
  `getUserPower`, the comparison with the app, and refusals or an offline board.
- **Device reasons**: `ChildStatus.Reason` shown beside an offline device; a response
  with no `DeviceSerialNo` routed by command name.

## 3. Simulated gateway demo (before hardware)

```bash
docker exec -it -w /app nano-hr-soft-web-1 python manage.py cgw_simulate \
  --url ws://ebkn:8770/cgw/ --serial CGW-00000000F001 --fid FHUI-FID-1 --lift LIFT-00000000000FF001
```

1. In Access Control → Gateways:
   - approve `CGW-00000000F001`;
   - then approve its FaceID and lift devices.
2. Enrol a test employee on the FaceID device, declare floors 1 (lobby) and 5, and
   add them to a test level for that employee. The simulator prints the
   `setUserPower` it received, and the page shows "in sync".
3. On the lift controller page, **Refresh board info** and **Read entries** show the
   board's own answers and compare its entries with the app's people.
4. Have the simulator send a recognition, a `LiftOpen` and an alarm: attendance and
   the lift history show them.
5. Stop and restart the simulator with buffered events: they arrive once each, in
   order.
6. **Clean up**: delete the test gateway `CGW-00000000F001`, its devices, the floors
   and the level.

## 4. Live check (hardware)

To be done with the owner, when the gateway firmware has T10, T12 and T13.

1. The real CGW connects to `wss://<server>/cgw/`. Approve it, then FID
   `HT2025010001`, then the lift board.
2. Give a test employee floor 5 → the board's `getUserPower` shows floor 5 and the
   right validity.
3. A face scan opens floor 5: attendance is recorded and `LiftOpen Result=OK` appears.
4. Remove the floors → the board's entry is gone.
5. Unplug the gateway's network for 10 minutes and scan twice. Reconnect: two
   attendance entries and two `LiftOpen` arrive, in order.
6. Record the results in `live-check.md`.
