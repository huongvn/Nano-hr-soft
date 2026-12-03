"""
EBKN encoding of access rules (specs/004-access-control, research R1 and
contracts/ebkn-access.md).

A terminal holds 50 access time zones with one window per weekday, and a user
points at up to five of them (TimeSet1..5). A user's combined week is split
into slot patterns (``access_windows.slot_patterns``); each distinct pattern
gets a zone number that stays stable while any user on that terminal needs it.

* zone 0 = any time, zone 1 = never: reserved, the same on every terminal;
* an unrestricted user is ``0, 1, 1, 1, 1``; unused slots point at "never",
  because a factory terminal's zones all allow any time (live-check.md);
* only the gateway drain allocates (under the terminal's op_lock); the web
  app only peeks.
"""

import hashlib
import json
from datetime import date

from django.db import transaction
from django.utils.translation import gettext as _

from biometric.access import UNRESTRICTED
from biometric.access_windows import DAY_MINUTES, slot_patterns
from biometric.models import EbknAccessZone, EbknTerminal, EbknUserState

ANY_TIME = EbknAccessZone.ANY_TIME
NEVER = EbknAccessZone.NEVER
FIRST_FREE = 2
LAST_ZONE = 49
TIME_SETS = 5

ANY_SECTIONS = [[0, DAY_MINUTES - 1]] * 7
NEVER_SECTIONS = [[0, 0]] * 7

# The terminal's section end is the last allowed minute (factory "any time"
# is "0, 1439"). App windows end exclusively, so one minute comes off.
# Confirmed or corrected by the live check (quickstart §3 step 3).
END_INCLUSIVE = True

FAR_PAST = date(2000, 1, 1)
FAR_FUTURE = date(2099, 12, 31)


class ZoneLimit(Exception):
    """The terminal has no free access time zone left."""


def to_sections(pattern):
    """A slot pattern (Monday first, None = closed) -> 7 sections, Sunday first."""
    monday_first = []
    for window in pattern:
        if window is None:
            monday_first.append([0, 0])
            continue
        start, end = int(window[0]), int(window[1])
        if END_INCLUSIVE:
            end -= 1
        monday_first.append([start, min(end, DAY_MINUTES - 1)])
    return [monday_first[6]] + monday_first[:6]


def pattern_key(sections):
    return hashlib.sha256(json.dumps(sections).encode()).hexdigest()


def _terminal(terminal):
    if isinstance(terminal, EbknTerminal):
        return terminal
    return EbknTerminal.objects.get(pk=terminal)


def ensure_reserved(terminal):
    terminal = _terminal(terminal)
    for number, sections in ((ANY_TIME, ANY_SECTIONS), (NEVER, NEVER_SECTIONS)):
        EbknAccessZone.objects.get_or_create(
            terminal=terminal,
            number=number,
            defaults={
                "key": pattern_key(sections),
                "sections": sections,
                "reserved": True,
            },
        )


def _allocate(terminal, sections):
    key = pattern_key(sections)
    zone = EbknAccessZone.objects.filter(terminal=terminal, key=key).first()
    if zone is not None:
        if not zone.in_use:
            zone.in_use = True
            zone.save(update_fields=["in_use", "updated_at"])
        return zone.number
    taken = set(
        EbknAccessZone.objects.filter(terminal=terminal, in_use=True).values_list(
            "number", flat=True
        )
    ) | {ANY_TIME, NEVER}
    free = [n for n in range(FIRST_FREE, LAST_ZONE + 1) if n not in taken]
    if not free:
        raise ZoneLimit(
            _(
                "The terminal has no free access time pattern left (it allows "
                "%(max)s). Simplify the schedules used on this terminal."
            )
            % {"max": LAST_ZONE + 1 - FIRST_FREE}
        )
    number = free[0]
    EbknAccessZone.objects.update_or_create(
        terminal=terminal,
        number=number,
        defaults={
            "key": key,
            "sections": sections,
            "reserved": False,
            "pushed": False,
            "in_use": True,
            "last_error": "",
        },
    )
    return number


def time_sets(terminal, windows):
    """TimeSet1..5 for a user with ``windows``; allocates zones as needed."""
    terminal = _terminal(terminal)
    with transaction.atomic():
        ensure_reserved(terminal)
        if windows is UNRESTRICTED:
            return [ANY_TIME] + [NEVER] * (TIME_SETS - 1)
        numbers = [
            _allocate(terminal, to_sections(pattern))
            for pattern in slot_patterns(windows)
        ]
    if not numbers:  # a "never" schedule
        return [NEVER] * TIME_SETS
    return numbers + [NEVER] * (TIME_SETS - len(numbers))


def peek_time_sets(terminal, windows):
    """Like time_sets, read-only: None when a zone is not allocated yet."""
    if windows is UNRESTRICTED:
        return [ANY_TIME] + [NEVER] * (TIME_SETS - 1)
    numbers = []
    for pattern in slot_patterns(windows):
        zone = EbknAccessZone.objects.filter(
            terminal=terminal, key=pattern_key(to_sections(pattern)), in_use=True
        ).first()
        if zone is None:
            return None
        numbers.append(zone.number)
    if not numbers:
        return [NEVER] * TIME_SETS
    return numbers + [NEVER] * (TIME_SETS - len(numbers))


def zones_to_push(terminal, numbers):
    """Zones among ``numbers`` the terminal does not hold yet, as dicts."""
    return [
        {"number": zone.number, "sections": zone.sections}
        for zone in EbknAccessZone.objects.filter(
            terminal=terminal, number__in=set(numbers), pushed=False
        ).order_by("number")
    ]


def mark_pushed(terminal_id, number, sections):
    EbknAccessZone.objects.filter(
        terminal_id=terminal_id, number=number, sections=sections
    ).update(pushed=True, last_error="")


def mark_zone_failed(terminal_id, number, error):
    EbknAccessZone.objects.filter(terminal_id=terminal_id, number=number).update(
        last_error=str(error)[:2000]
    )


def release_unused(terminal):
    """Free the numbers no user on the terminal holds any more."""
    terminal = _terminal(terminal)
    held = set()
    for sets in EbknUserState.objects.filter(
        mapping__device_id=terminal.device_id
    ).values_list("time_sets", flat=True):
        held.update(sets or [])
    EbknAccessZone.objects.filter(
        terminal=terminal, reserved=False, in_use=True
    ).exclude(number__in=held).update(in_use=False)


def section_fields(sections):
    return {f"TimeSection_{i}": f"{s}, {e}" for i, (s, e) in enumerate(sections)}


# -- validity dates -------------------------------------------------------------


def encode_date(value):
    return ((value.year - 2000) << 16) + (value.month << 8) + value.day


def period_value(validity):
    """What the terminal should hold, as stored on EbknUserState.period."""
    if validity is None or validity.source == "off":
        return {"used": False}
    if validity.valid_from is None and validity.valid_to is None:
        return {"used": False}
    return {
        "used": True,
        "from": validity.valid_from.isoformat() if validity.valid_from else None,
        "to": validity.valid_to.isoformat() if validity.valid_to else None,
    }


def period_fields(period):
    """UserPeriod_* fields of SetUserData for a period_value."""
    if not period.get("used"):
        return {
            "UserPeriod_Used": "No",
            "UserPeriod_Start": str(encode_date(FAR_PAST)),
            "UserPeriod_End": str(encode_date(FAR_PAST)),
        }
    start = date.fromisoformat(period["from"]) if period.get("from") else FAR_PAST
    end = date.fromisoformat(period["to"]) if period.get("to") else FAR_FUTURE
    return {
        "UserPeriod_Used": "Yes",
        "UserPeriod_Start": str(encode_date(start)),
        "UserPeriod_End": str(encode_date(end)),
    }
