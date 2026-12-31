"""
Gateway-generated events (contract §5.1–5.3; lift events in US4).

Each handler stores first, then returns the ACK fields. Control events
(ChildStatus, GwStatus, GwAlert) are acknowledged even while the device they
describe waits for approval (contract §1.4), otherwise Nano could never learn
about it. Replays never overwrite newer state.
"""

import logging
from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from biometric.models import (
    BiometricDevices,
    CgwGateway,
    EbknTerminal,
    GwAlert,
    LiftBoard,
)

logger = logging.getLogger(__name__)

LIFT_PREFIX = "LIFT-"
HEADER_FIELDS = {"DeviceSerialNo", "TerminalType", "TransID"}


def parse_gw_time(value):
    """'2026-12-07 15:22:34' (local) -> aware datetime, or None."""
    try:
        naive = datetime.strptime((value or "").strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return timezone.make_aware(naive, timezone.get_default_timezone())


def _newer(incoming, stored):
    return incoming is None or stored is None or incoming >= stored


def _same_owner(gateway, child_company_id, attached_gateway=None):
    """
    Ownership rule for ChildStatus (005 spec Edge Cases, research R3):

    A serial unknown to Nano creates a child in the reporting gateway's
    company. A known child may be updated and may move to another gateway
    **of the same company** - that is the documented device-move flow, which
    keeps the device's identity, state and approval. A gateway of a different
    company must not re-parent it, change its status, or get it bound to its
    own socket: that would hand one company control of another's approved
    terminal or lift board. Both the child's own company and the company of
    its current gateway (if any) have to match the reporting gateway.
    """
    owner_id = gateway.company_id_id
    if child_company_id != owner_id:
        return False
    return attached_gateway is None or attached_gateway.company_id_id == owner_id


# -- ChildStatus (§5.1) ----------------------------------------------------------


def child_status(gateway_id, fields):
    """Create or update the child the report describes. Returns its kind."""
    serial = (fields.get("DeviceSerialNo") or "").strip()
    if not serial or serial.startswith("CGW-"):
        return None
    gw = CgwGateway.objects.entire().filter(pk=gateway_id).first()
    if gw is None:
        return None
    online = (fields.get("Online") or "").strip() == "1"
    seen = parse_gw_time(fields.get("LastSeen")) or timezone.now()
    firmware = (fields.get("Firmware") or "")[:64]
    # ChildStatus may say why a device is offline (timeout, disconnected, …).
    reason = "" if online else (fields.get("Reason") or "").strip()[:255]
    with transaction.atomic():
        if serial.startswith(LIFT_PREFIX):
            board, created = (
                LiftBoard.objects.entire()
                .select_related("gateway")
                .get_or_create(
                    serial=serial[:40],
                    defaults={
                        "gateway": gw,
                        "device_key": serial[len(LIFT_PREFIX) :][:16],
                        "name": serial[:100],
                        "company_id": gw.company_id,
                    },
                )
            )
            if not created and not _same_owner(gw, board.company_id_id, board.gateway):
                logger.warning(
                    "CGW %s: ChildStatus for %s from another company ignored",
                    gw.serial,
                    serial,
                )
                return None
            if _newer(seen, board.last_seen):
                LiftBoard.objects.entire().filter(pk=board.pk).update(
                    gateway=gw,
                    online=online,
                    last_seen=seen,
                    firmware=firmware,
                    state_reason=reason,
                )
            return "lift"
        terminal = (
            EbknTerminal.objects.select_related("device", "gateway")
            .filter(serial_no=serial)
            .first()
        )
        if terminal is None:
            device = BiometricDevices.objects.create(
                name=serial[:100],
                machine_type="ebkn",
                device_direction="system",
                company_id=gw.company_id,
            )
            terminal = EbknTerminal.objects.create(
                device=device,
                serial_no=serial,
                state=EbknTerminal.STATE_PENDING,
                gateway=gw,
                terminal_type=(fields.get("TerminalType") or "")[:64],
            )
        elif not _same_owner(gw, terminal.device.company_id_id, terminal.gateway):
            logger.warning(
                "CGW %s: ChildStatus for %s from another company ignored",
                gw.serial,
                serial,
            )
            return None
        if _newer(seen, terminal.last_seen):
            EbknTerminal.objects.filter(pk=terminal.pk).update(
                gateway=gw,
                online_via_gateway=online,
                child_firmware=firmware,
                last_seen=seen,
                state_reason=reason,
                terminal_type=(fields.get("TerminalType") or terminal.terminal_type)[
                    :64
                ],
            )
    return "fid"


# -- GwStatus (§5.2) and GetGwStatus answers (§5.4) -------------------------------------


def gw_status(gateway_id, fields, force=False):
    """Keep the latest status; an older report never overwrites a newer one."""
    gw = CgwGateway.objects.entire().filter(pk=gateway_id).first()
    if gw is None:
        return
    reported = parse_gw_time(fields.get("Time")) or timezone.now()
    if not force and not _newer(reported, gw.status_at):
        return
    status = {
        k: v for k, v in fields.items() if k not in HEADER_FIELDS and k != "Result"
    }
    updates = {"status": status, "status_at": reported}
    if fields.get("Firmware"):
        updates["firmware"] = fields["Firmware"][:64]
    mode = (fields.get("LiftMode") or "").strip()
    if mode in ("enable", "direct"):
        updates["lift_mode"] = mode
    CgwGateway.objects.entire().filter(pk=gateway_id).update(**updates)


# -- GwAlert (§5.3) ------------------------------------------------------------------------


def gw_alert(gateway_id, fields):
    """Store once per (gateway, TransID). Returns True when new."""
    try:
        trans_id = int(fields.get("TransID") or 0)
    except ValueError:
        trans_id = 0
    try:
        with transaction.atomic():
            GwAlert.objects.create(
                gateway_id=gateway_id,
                trans_id=trans_id,
                code=(fields.get("Code") or "")[:40],
                detail=fields.get("Detail") or "",
                time=parse_gw_time(fields.get("Time")) or timezone.now(),
            )
    except IntegrityError:
        return False
    return True


# -- LiftOpen / LiftLog (§4.3, §4.4; US4) -------------------------------------------------


def _int_or_none(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _doors(values):
    """'3', ['3', '5'] -> [3, 5]: valid floor numbers only, in order, once."""
    from biometric.cgw.liftxml import as_list

    doors = []
    for value in as_list(values):
        door = _int_or_none(value)
        if door is not None and 1 <= door <= 64 and door not in doors:
            doors.append(door)
    return doors


def _door_bits(bits):
    """doorIdInfo: 64 '0'/'1', one per floor -> the floors that are set."""
    return [i + 1 for i, bit in enumerate((bits or "")[:64]) if bit == "1"]


def lift_event(board_id, name, fields):
    """
    Store a LiftOpen or LiftLog once per (board, TransID). The employee is
    found through the FaceID mapping of the board's gateway (cardSN = the
    terminal user ID, D14). Returns True when new.
    """
    from biometric import access
    from biometric.models import LiftEvent

    board = LiftBoard.objects.entire().select_related("gateway").get(pk=board_id)
    if name == "LiftOpen":
        user_id = fields.get("UserID") or fields.get("cardSN") or ""
        row = {
            "kind": LiftEvent.KIND_OPEN,
            "time": parse_gw_time(fields.get("Time")),
            "floors": _doors(fields.get("FloorsOpened")),
            "trigger": (fields.get("Trigger") or "")[:16],
            "result": (fields.get("Result") or "")[:16],
            "reason": (fields.get("Reason") or "")[:40],
            "fid_log_id": (fields.get("FidLogID") or "")[:32],
            "latency_ms": _int_or_none(fields.get("LatencyMs")),
        }
    else:
        user_id = fields.get("cardSN") or ""
        alarm = _int_or_none(fields.get("alarmCode"))
        row = {
            "kind": LiftEvent.KIND_LOG,
            "time": parse_gw_time(fields.get("passTime")),
            "floors": _door_bits(fields.get("doorIdInfo")),
            "alarm_code": alarm or None,
        }
    user_id = "" if str(user_id).strip() in ("", "0") else str(user_id).strip()[:100]
    employee = access.lift_people(board).get(user_id) if user_id else None
    try:
        with transaction.atomic():
            LiftEvent.objects.create(
                board=board,
                trans_id=_int_or_none(fields.get("TransID")) or 0,
                user_id=user_id,
                employee=employee,
                raw={k: v for k, v in fields.items() if k not in HEADER_FIELDS},
                **{**row, "time": row["time"] or timezone.now()},
            )
    except IntegrityError:
        return False  # a replay: already stored, still acknowledged
    return True
