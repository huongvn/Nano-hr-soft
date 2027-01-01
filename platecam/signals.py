"""
Capture triggers and file cleanup (specs/006-plate-cameras, R2/R8).

A FaceID recognition (``EbknLog``) creates one ``PlateCapture`` per enabled
pairing that matches its terminal and event kind. Everything here is wrapped so a
capture problem can never break recognition storage or attendance.
"""

import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext as _

from biometric.models import BiometricEmployees, EbknLog
from platecam.models import PlateCapture, PlatePhoto, PlateVehicle
from platecam.plates import rematch_vehicle
from platecam.wake import notify

logger = logging.getLogger(__name__)

LATE_REASON = _("The event is older than the capture window.")
DELAY_REASON = _(
    "The photo could not be taken in time; a later one would show another vehicle."
)
# Terminal clocks are read in whole seconds, twice.
CLOCK_SLACK = 3


def is_late(moment, now=None):
    """True when a photo taken now would no longer show this event's vehicle."""
    window = int(getattr(settings, "HORILLA_PLATE_CAPTURE_WINDOW", 120))
    return ((now or timezone.now()) - moment).total_seconds() > window


def maximum_delay():
    return float(getattr(settings, "HORILLA_PLATE_MAX_DELAY", 3.0))


def is_old_event(log, now):
    """
    True when a terminal sent this event long after it happened. Its clock may be
    wrong, so the last known clock error is taken off; an event that is recent by
    either reading counts, as the clock may have been set since.
    """
    age = (now - log.punched_at).total_seconds()
    drift = log.terminal.clock_drift
    if drift is None:
        return is_late(log.punched_at, now)
    corrected = age + drift.total_seconds()
    return min(abs(age), abs(corrected)) > maximum_delay() + CLOCK_SLACK


def queue_captures(log):
    """Create queued/skipped captures for one newly stored recognition log."""
    from platecam import plates
    from platecam.models import CameraPairing

    pairings = list(
        CameraPairing.objects.entire()
        .filter(terminal_id=log.terminal_id, enabled=True, camera__enabled=True)
        .select_related("camera")
    )
    if not pairings:
        return []
    kind = plates.log_event_kind(log)
    now = timezone.now()
    late = is_old_event(log, now)
    created = []
    for pairing in pairings:
        if not plates.pairing_matches(pairing, kind):
            continue
        if not plates.in_window(pairing, log.punched_at):
            continue
        defaults = {
            "camera_name": pairing.camera.name,
            "direction": pairing.camera.direction,
            "company_id": pairing.camera.company_id,
            "terminal": log.terminal,
            "terminal_serial": log.terminal.serial_no[:100],
            "employee": log.employee_id,
            "event_kind": kind,
            "event_at": log.punched_at,
            "state": PlateCapture.SKIPPED if late else PlateCapture.QUEUED,
            "last_error": str(LATE_REASON) if late else "",
            "finished_at": now if late else None,
        }
        try:
            with transaction.atomic():
                capture, was_created = PlateCapture.objects.entire().get_or_create(
                    camera=pairing.camera, log=log, defaults=defaults
                )
        except IntegrityError:
            continue
        if was_created:
            created.append(capture)
    if any(capture.state == PlateCapture.QUEUED for capture in created):
        notify()
    return created


@receiver(post_save, sender=EbknLog)
def _on_log_saved(sender, instance, created, **kwargs):
    if not created:
        return
    try:
        queue_captures(instance)
    except Exception:
        logger.exception("Plate camera queueing failed for EBKN log %s", instance.pk)


@receiver(post_save, sender=BiometricEmployees)
def _on_mapping_saved(sender, instance, **kwargs):
    """Attach the employee to captures of an earlier unmatched recognition."""
    try:
        if not instance.employee_id:
            return
        device = instance.device_id
        terminal = getattr(device, "ebkn_terminal", None)
        if terminal is None:
            return
        PlateCapture.objects.entire().filter(
            log__terminal_id=terminal.pk,
            log__user_id=instance.user_id,
            employee__isnull=True,
        ).update(employee=instance.employee_id)
    except Exception:
        logger.exception("Syncing the employee on plate captures failed")


@receiver(post_save, sender=PlateVehicle)
def _on_vehicle_saved(sender, instance, **kwargs):
    rematch_vehicle(instance)


@receiver(post_delete, sender=PlateCapture)
@receiver(post_delete, sender=PlatePhoto)
def _delete_capture_files(sender, instance, **kwargs):
    for field_name in ("image", "crop"):
        field = getattr(instance, field_name, None)
        if not field:
            continue
        try:
            field.delete(save=False)
        except OSError:
            logger.warning("Plate capture file %s was already gone", field.name)
        except Exception:
            logger.exception("Deleting %s of %s failed", field_name, instance)
