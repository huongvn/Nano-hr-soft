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
    with transaction.atomic():
        if serial.startswith(LIFT_PREFIX):
            board, _created = LiftBoard.objects.entire().get_or_create(
                serial=serial[:40],
                defaults={
                    "gateway": gw,
                    "device_key": serial[len(LIFT_PREFIX) :][:16],
                    "name": serial[:100],
                    "company_id": gw.company_id,
                },
            )
            if _newer(seen, board.last_seen):
                LiftBoard.objects.entire().filter(pk=board.pk).update(
                    gateway=gw, online=online, last_seen=seen, firmware=firmware
                )
            return "lift"
        terminal = EbknTerminal.objects.filter(serial_no=serial).first()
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
        if _newer(seen, terminal.last_seen):
            EbknTerminal.objects.filter(pk=terminal.pk).update(
                gateway=gw,
                online_via_gateway=online,
                child_firmware=firmware,
                last_seen=seen,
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
