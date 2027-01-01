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


# PlateCapture states before a photo is taken and read.
WAITING_STATES = {"queued", "pulling", "ocr_queued", "ocr_running", "more"}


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


def event_direction(captures, employee_id):
    """
    Which way a recognition went, from all its captures (FR-025): "in", "out",
    "check" (nothing certain tells the ways apart), "unknown", or "reading" while a
    photo is still being taken or read. "in_check" and "out_check" rest on a plate
    only suggested from the register (008, FR-003).
    """
    declared = [capture for capture in captures if capture.direction]
    if any(capture.state in WAITING_STATES for capture in declared):
        return "reading"
    read = [capture for capture in declared if capture.plate_key]
    if not read:
        return "unknown"
    # The employee's own vehicle counts, whatever stands in the other lane.
    own = {
        capture.direction
        for capture in read
        if employee_id and capture.vehicle
        if capture.vehicle.employee_id == employee_id
    }
    ways = {capture.direction for capture in read}
    if len(own) == 1:
        return own.pop()
    if not any(capture.needs_checking for capture in read):
        return ways.pop() if len(ways) == 1 else "check"
    suggested = {
        capture.direction
        for capture in read
        if capture.needs_checking and capture.suggested_plate
    }
    if not own and len(suggested) == 1:
        return f"{suggested.pop()}_check"
    return "check"


def match_vehicle(capture, vehicles=None):
    """
    The registry vehicle for a capture, or None. A plate that needs checking is
    not a certain match (008, FR-003); empty plates never match.
    """
    from .models import PlateVehicle

    if capture.needs_checking or not capture.plate_key:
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


def rematch_vehicle(vehicle):
    """
    Bring existing captures in line with a saved vehicle (FR-011): drop matches its
    plate no longer fits, and match unmatched captures of its plate. A disabled
    vehicle keeps its old captures but takes no new ones.
    """
    from .models import PlateCapture

    captures = PlateCapture.objects.entire()
    captures.filter(vehicle=vehicle).exclude(
        plate_key=vehicle.plate_key, company_id=vehicle.company_id_id
    ).update(vehicle=None)
    if vehicle.enabled and vehicle.plate_key:
        captures.filter(
            vehicle__isnull=True,
            company_id=vehicle.company_id_id,
            plate_key=vehicle.plate_key,
        ).exclude(review=PlateCapture.CHECK).update(vehicle=vehicle)
