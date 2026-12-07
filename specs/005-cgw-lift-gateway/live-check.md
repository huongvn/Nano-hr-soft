# Live check: Canopi Gateway (005)

## Baseline (T001), 2026-12-07

- **Branch**: `005-cgw-lift-gateway`, from `develops` at `d30cbb5bb`.
- **`biometric` suite**: 212 tests, **OK**.

## MVP (US1 + US2), 2026-12-07

**Automated tests**: `biometric` gives 243 tests, all OK (212 before and 31 new):

| Test file | What it covers |
|---|---|
| `test_cgw_session` | Register, Login, KeepAlive; the newest connection wins; stale gateways |
| `test_cgw_routing` | children created as pending; control events ACKed while children wait; duplicates; older reports ignored; devices moving gateways; unknown or unapproved data held |
| `test_cgw_child_fid` | the FID child bound like a 002 terminal; sync, ACK with `TransID`, old `TimeLog`, duplicates, order, `DeviceOffline`, 004 zones |
| `test_cgw_views` | the Gateways list and page, Add, approvals, permissions, company scoping |

**Live stack with the simulated gateway** (`manage.py cgw_simulate`, through
`ws://ebkn:8770/cgw/`, after restarting `ebkn`):

1. **Unknown gateway** `CGW-00000000F001` → `Register Fail`, and it is listed under
   "Gateways that tried to connect".
2. **Added** (as the Add action does) → `Register` returns a token, and the gateway is
   pending.
3. **Approved** through the view (`POST …/state/approve/`) → `Login OK`.
   `ChildStatus` (FID and LIFT), `GwStatus` and `KeepAlive` are all acknowledged, and
   both children are created as pending.
4. **Both children approved** through the view.
   - On the next login, Nano bound the FID child and read its clock through the
     gateway (`GetTime` for `FHUI-FID-1`), and stored it.
   - `TimeLog_v2` was ACKed with `DeviceSerialNo=FHUI-FID-1, TransID=4, Result=OK`
     and stored.
   - User 99999 has no mapping, so the log stays unmatched, as designed.
5. **Disconnect** → the child shows offline.

**Clean-up**: the test gateway, both children (terminal and device), the log and the
audit rows were deleted; nothing is left.

**nginx**: `location /cgw/` was added; `nginx -t` passes, checked in a throwaway
`--rm` container.
