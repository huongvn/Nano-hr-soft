"""
Register / Login / KeepAlive for Canopi Gateways (contract §1.3, research R2).

The rules are those of the 002 terminals (biometric/ebkn/session.py): an
unknown serial is refused and listed; Register always leaves the gateway
pending; Login is OK only for an approved gateway presenting its token; a
gateway that stays silent is marked offline.
"""

import hmac
import re
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from biometric.ebkn import codec
from biometric.ebkn.session import (
    FAIL,
    FAIL_ACCESS_DENIED,
    FAIL_UNKNOWN_TOKEN,
    OK,
    SessionResult,
    hash_token,
    note_unknown,
)
from biometric.models import CgwGateway

SERIAL_RE = re.compile(r"^CGW-[0-9A-Fa-f]{12}$")
TERMINAL_TYPE = "CGW"
STALE_AFTER = timedelta(seconds=90)  # KeepAlive every 30 s (contract §1.3)


def valid_serial(serial):
    return bool(SERIAL_RE.match(serial or ""))


def register(serial, terminal_type="", ip=None, now=None):
    now = now or timezone.now()
    if not valid_serial(serial):
        return SessionResult(FAIL, close=True)
    with transaction.atomic():
        gw = (
            CgwGateway.objects.entire()
            .select_for_update()
            .filter(serial=serial)
            .first()
        )
        if gw is None:
            note_unknown(serial, terminal_type or TERMINAL_TYPE, ip, now)
            return SessionResult(FAIL, close=True)
        if gw.state == CgwGateway.STATE_BLOCKED:
            return SessionResult(FAIL, close=True)
        token = secrets.token_hex(16)
        updates = {
            "token_hash": hash_token(token),
            "state": CgwGateway.STATE_PENDING,
            "connected": True,
            "last_seen": now,
            "last_ip": ip,
        }
        if gw.state == CgwGateway.STATE_APPROVED:
            updates["state_reason"] = _(
                "Registered again on %(when)s (reset, new credentials or another "
                "device using this serial). Approve it again if this is expected."
            ) % {"when": timezone.localtime(now).strftime("%Y-%m-%d %H:%M")}
        CgwGateway.objects.entire().filter(pk=gw.pk).update(**updates)
    return SessionResult(OK, terminal_id=gw.pk, token=token)


def login(serial, token, ip=None, now=None):
    now = now or timezone.now()
    if not valid_serial(serial):
        return SessionResult(FAIL, close=True)
    gw = CgwGateway.objects.entire().filter(serial=serial).first()
    if gw is None:
        note_unknown(serial, TERMINAL_TYPE, ip, now)
        return SessionResult(FAIL_UNKNOWN_TOKEN)
    if not gw.token_hash or not hmac.compare_digest(
        gw.token_hash, hash_token(token or "")
    ):
        return SessionResult(FAIL_UNKNOWN_TOKEN)
    if gw.state == CgwGateway.STATE_BLOCKED:
        return SessionResult(FAIL_ACCESS_DENIED, close=True)
    CgwGateway.objects.entire().filter(pk=gw.pk).update(
        connected=True, last_seen=now, last_ip=ip
    )
    if gw.state != CgwGateway.STATE_APPROVED:
        # Token proven, approval missing: keep the socket so approving it
        # takes effect at once.
        return SessionResult(FAIL_ACCESS_DENIED, terminal_id=gw.pk)
    return SessionResult(OK, terminal_id=gw.pk, trusted=True)


def keep_alive(gateway_id, ip=None, now=None):
    now = now or timezone.now()
    updates = {"connected": True, "last_seen": now}
    if ip:
        updates["last_ip"] = ip
    CgwGateway.objects.entire().filter(pk=gateway_id).update(**updates)
    return codec.format_device_time(now)


def touch(gateway_id, now=None):
    CgwGateway.objects.entire().filter(pk=gateway_id).update(
        connected=True, last_seen=now or timezone.now()
    )


def disconnected(gateway_id):
    CgwGateway.objects.entire().filter(pk=gateway_id).update(connected=False)
    # Its children are reachable only through it.
    from biometric.models import EbknTerminal, LiftBoard

    EbknTerminal.objects.filter(gateway_id=gateway_id).update(connected=False)
    LiftBoard.objects.entire().filter(gateway_id=gateway_id).update(online=False)


def mark_stale(now=None, stale_after=STALE_AFTER):
    now = now or timezone.now()
    ids = list(
        CgwGateway.objects.entire()
        .filter(connected=True, last_seen__lt=now - stale_after)
        .values_list("pk", flat=True)
    )
    for gateway_id in ids:
        disconnected(gateway_id)
    return ids


def mark_all_disconnected():
    for gateway_id in (
        CgwGateway.objects.entire().filter(connected=True).values_list("pk", flat=True)
    ):
        disconnected(gateway_id)


def trust_of(gateway_id):
    row = (
        CgwGateway.objects.entire()
        .filter(pk=gateway_id)
        .values_list("state", "token_hash")
        .first()
    )
    return row or (None, None)
