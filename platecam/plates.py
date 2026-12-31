"""
Plate text helpers and event-kind classification (specs/006-plate-cameras, R2/R6).

A plate is shown as read/corrected (``plate``) and compared through a normalised
key (``plate_key``: A-Z and 0-9 only), so "30A-123.45" and "30a 12345" match.
"""

import re

from django.utils import timezone
from django.utils.translation import gettext_lazy as _

KEEP_DISPLAY = re.compile(r"[^A-Z0-9\-. ]+")
KEEP_KEY = re.compile(r"[^A-Z0-9]+")

# Event kinds a FaceID recognition can be, and the kinds a pairing can name.
ARRIVAL = "arrival"
DEPARTURE = "departure"
REFUSED = "refused"
EVENT_KINDS = [
    ("any", _("Any event")),
    ("recognition", _("Recognition (arrival or departure)")),
    (ARRIVAL, _("Arrival")),
    (DEPARTURE, _("Departure")),
    (REFUSED, _("Refused")),
]
CAPTURE_EVENT_KINDS = [
    (ARRIVAL, _("Arrival")),
    (DEPARTURE, _("Departure")),
    (REFUSED, _("Refused")),
]


def clean_plate(text):
    """Display form: trimmed, upper-case, spaces collapsed, unknown symbols dropped."""
    value = (text or "").strip().upper()
    value = KEEP_DISPLAY.sub("", value)
    value = " ".join(value.split())
    return value[:32]


def normalise_plate(text):
    """Comparison key: upper-case A-Z and 0-9 only."""
    return KEEP_KEY.sub("", (text or "").upper())[:32]


def log_event_kind(log):
    """
    What kind of FaceID event an EbknLog is: refused, arrival or departure.
    Uses the same direction helper as 002's attendance application.
    """
    from biometric.ebkn import logs as ebkn_logs

    if not ebkn_logs.is_attendance_action(log.action):
        return REFUSED
    terminal = log.terminal
    direction = ebkn_logs._direction(log, terminal.device)
    return ARRIVAL if direction == "in" else DEPARTURE


def pairing_matches(pairing, kind):
    if pairing.event_kind == "any":
        return True
    if pairing.event_kind == "recognition":
        return kind in (ARRIVAL, DEPARTURE)
    return pairing.event_kind == kind


def in_window(pairing, moment=None):
    """True when no window is set, or the local time of ``moment`` is inside it."""
    start, end = pairing.window_start, pairing.window_end
    if start is None and end is None:
        return True
    moment = moment or timezone.now()
    local = timezone.localtime(moment).time().replace(microsecond=0)
    if start is None or end is None:
        return False
    if start <= end:
        return start <= local <= end
    # Overnight window, e.g. 22:00-06:00.
    return local >= start or local <= end


def match_vehicle(capture, vehicles=None):
    """
    The registry vehicle for a capture, or None. A low-confidence reading is
    not treated as a certain match (FR-005); empty plates never match.
    """
    from .models import PlateVehicle

    if capture.low_confidence or not capture.plate_key:
        return None
    queryset = vehicles if vehicles is not None else PlateVehicle.objects.entire()
    return (
        queryset.filter(
            company_id=capture.company_id_id,
            plate_key=capture.plate_key,
            enabled=True,
        )
        .order_by("pk")
        .first()
    )
