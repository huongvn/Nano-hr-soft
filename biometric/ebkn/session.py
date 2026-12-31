"""
Trust rules for EBKN terminals: Register, Login, KeepAlive, liveness.

Plain synchronous ORM code, so it is tested without a network; the gateway
calls it through ``sync_to_async``. Mirrors the production reference
(canopi-timekeeper websocket-server.js) with two deliberate differences: a
serial nobody has added is refused instead of auto-created, and tokens are
stored only as SHA-256 hashes.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext as _

from biometric.ebkn import codec
from biometric.models import EBKN_SERIAL_RE, EbknTerminal, EbknUnknownAttempt

UNKNOWN_ATTEMPT_THROTTLE = timedelta(minutes=1)
STALE_AFTER = timedelta(seconds=90)

OK = "OK"
FAIL = "Fail"
FAIL_UNKNOWN_TOKEN = "FailUnknownToken"
FAIL_ACCESS_DENIED = "FailAccessDenied"


@dataclass
class SessionResult:
    """
    What the gateway should do with a Register or Login.

    ``result`` goes back in <Result>. ``terminal_id`` is set when the socket
    has proven it holds this serial (it may then own the serial's slot);
    ``trusted`` when its events may be stored. ``close`` asks the gateway to
    drop the socket.
    """

    result: str
    terminal_id: int = None
    trusted: bool = False
    token: str = None
    close: bool = False


def hash_token(token):
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def valid_serial(serial):
    return bool(EBKN_SERIAL_RE.match(serial or ""))


def note_unknown(serial, terminal_type="", ip=None, now=None):
    """Record a connection from a serial nobody added; at most one write a minute."""
    now = now or timezone.now()
    attempt = EbknUnknownAttempt.objects.filter(serial_no=serial).first()
    if attempt is None:
        EbknUnknownAttempt.objects.create(
            serial_no=serial,
            terminal_type=(terminal_type or "")[:64],
            last_seen=now,
            last_ip=ip,
        )
        return
    if now - attempt.last_seen < UNKNOWN_ATTEMPT_THROTTLE:
        return
    EbknUnknownAttempt.objects.filter(pk=attempt.pk).update(
        attempts=F("attempts") + 1, last_seen=now, last_ip=ip
    )


def register(serial, terminal_type="", ip=None, now=None):
    """
    Issue a new token. Register always leaves the terminal pending: a serial
    proves nothing, so an approved terminal that registers again (factory
    reset, lost token, impostor) must be approved again (FR-004).
    """
    now = now or timezone.now()
    if not valid_serial(serial):
        return SessionResult(FAIL, close=True)
    with transaction.atomic():
        terminal = (
            EbknTerminal.objects.select_for_update().filter(serial_no=serial).first()
        )
        if terminal is None:
            note_unknown(serial, terminal_type, ip, now)
            return SessionResult(FAIL, close=True)
        if terminal.state == EbknTerminal.STATE_BLOCKED:
            return SessionResult(FAIL, close=True)

        token = secrets.token_hex(16)
        updates = {
            "token_hash": hash_token(token),
            "state": EbknTerminal.STATE_PENDING,
            "connected": True,
            "last_seen": now,
            "last_ip": ip,
        }
        if terminal_type:
            updates["terminal_type"] = terminal_type[:64]
        if terminal.state == EbknTerminal.STATE_APPROVED:
            updates["state_reason"] = _(
                "Registered again on %(when)s (reset, new credentials or another "
                "device using this serial). Approve it again if this is expected."
            ) % {"when": timezone.localtime(now).strftime("%Y-%m-%d %H:%M")}
        EbknTerminal.objects.filter(pk=terminal.pk).update(**updates)
    return SessionResult(OK, terminal_id=terminal.pk, token=token)


def login(serial, token, ip=None, now=None):
    """OK only for an approved terminal presenting the token issued to it."""
    now = now or timezone.now()
    if not valid_serial(serial):
        return SessionResult(FAIL, close=True)
    terminal = EbknTerminal.objects.filter(serial_no=serial).first()
    if terminal is None:
        note_unknown(serial, "", ip, now)
        return SessionResult(FAIL_UNKNOWN_TOKEN)
    if not terminal.token_hash or not hmac.compare_digest(
        terminal.token_hash, hash_token(token)
    ):
        return SessionResult(FAIL_UNKNOWN_TOKEN)
    if terminal.state == EbknTerminal.STATE_BLOCKED:
        return SessionResult(FAIL_ACCESS_DENIED, close=True)

    EbknTerminal.objects.filter(pk=terminal.pk).update(
        connected=True, last_seen=now, last_ip=ip
    )
    if terminal.state != EbknTerminal.STATE_APPROVED:
        # Token proven, approval missing: hold the socket so approving it
        # takes effect at once (reference /device/authorize).
        return SessionResult(FAIL_ACCESS_DENIED, terminal_id=terminal.pk)
    return SessionResult(OK, terminal_id=terminal.pk, trusted=True)


def keep_alive(terminal_id, dev_time="", ip=None, now=None):
    """Record liveness and the terminal clock; return ServerTime for the reply."""
    now = now or timezone.now()
    updates = {"connected": True, "last_seen": now}
    if ip:
        updates["last_ip"] = ip
    if dev_time:
        try:
            updates["device_clock"] = codec.parse_device_time(dev_time)
            updates["clock_checked_at"] = now
        except codec.CodecError:
            pass
    EbknTerminal.objects.filter(pk=terminal_id).update(**updates)
    return codec.format_device_time(now)


def touch(terminal_id, now=None):
    """Any message counts as a sign of life."""
    EbknTerminal.objects.filter(pk=terminal_id).update(
        connected=True, last_seen=now or timezone.now()
    )


def record_clock(terminal_id, dev_time, now=None):
    now = now or timezone.now()
    try:
        clock = codec.parse_device_time(dev_time)
    except codec.CodecError:
        return
    EbknTerminal.objects.filter(pk=terminal_id).update(
        device_clock=clock, clock_checked_at=now
    )


def disconnected(terminal_id):
    EbknTerminal.objects.filter(pk=terminal_id).update(connected=False)


def mark_stale(now=None, stale_after=STALE_AFTER):
    """
    A terminal that loses power never closes its socket. Treat silence longer
    than ``stale_after`` as offline (FR-012, SC-007). Returns the ids marked.
    """
    now = now or timezone.now()
    stale = EbknTerminal.objects.filter(
        connected=True,
        last_seen__lt=now - stale_after,
        # Behind a Canopi Gateway: liveness follows the gateway (005).
        gateway__isnull=True,
    ).values_list("pk", flat=True)
    ids = list(stale)
    if ids:
        EbknTerminal.objects.filter(pk__in=ids).update(connected=False)
    return ids


def mark_all_disconnected():
    """At gateway start no socket is open, whatever the table says."""
    EbknTerminal.objects.filter(connected=True).update(connected=False)


def trust_of(terminal_id):
    """(state, token_hash) for re-checking a held socket after admin actions."""
    row = (
        EbknTerminal.objects.filter(pk=terminal_id)
        .values_list("state", "token_hash")
        .first()
    )
    return row or (None, None)
