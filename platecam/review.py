"""
Plates that need a person, and how right the accepted ones are
(specs/008-plate-accuracy, research R6 and R7).
"""

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from platecam import decide
from platecam.plates import match_vehicle, normalise_plate


def suggest_plate(capture):
    """
    The one plate registered to the recognised employee that is a single character
    away, or "". A plate that is itself registered needs no suggestion.
    """
    from platecam.models import PlateVehicle

    if not capture.employee_id or not capture.plate_key:
        return ""
    vehicles = PlateVehicle.objects.entire().filter(
        company_id=capture.company_id_id, enabled=True
    )
    if vehicles.filter(plate_key=capture.plate_key).exists():
        return ""
    near = {
        key: plate
        for key, plate in vehicles.filter(employee=capture.employee_id).values_list(
            "plate_key", "plate"
        )
        if decide.distance(key, capture.plate_key) == 1
    }
    return next(iter(near.values())) if len(near) == 1 else ""


def own_plates(capture):
    """Keys of the plates registered to the recognised employee."""
    from platecam.models import PlateVehicle

    if not capture.employee_id:
        return set()
    return set(
        PlateVehicle.objects.entire()
        .filter(
            company_id=capture.company_id_id,
            enabled=True,
            employee=capture.employee_id,
        )
        .values_list("plate_key", flat=True)
    )


def settle(capture, plate, user, sample=""):
    """A person says what the plate is; a reading still under way is dropped."""
    from platecam.models import PlateCapture, PlateReading

    with transaction.atomic():
        capture = PlateCapture.objects.entire().select_for_update().get(pk=capture.pk)
        capture.plate = plate
        capture.plate_key = normalise_plate(plate)
        capture.review = PlateCapture.SETTLED
        capture.review_reasons = []
        capture.suggested_plate = ""
        capture.corrected_by = user
        capture.corrected_at = timezone.now()
        capture.state = PlateCapture.SAVED
        capture.photos_done = True
        capture.claimed_at = None
        capture.last_error = ""
        capture.finished_at = capture.finished_at or timezone.now()
        capture.vehicle = match_vehicle(capture)
        if sample:
            capture.sample_result = sample
        PlateReading.objects.create(
            capture=capture,
            kind=PlateReading.KIND_MANUAL,
            plate=plate,
            plate_key=capture.plate_key,
            round=capture.reading_round,
            by_user=user,
        )
        capture.save()
    drop_more_photos(capture)
    return capture


def drop_more_photos(capture):
    """Only the photo that shows the plate best is kept for good (FR-008)."""
    for photo in capture.more_photos.all():
        photo.delete()  # its file goes with it


def figures(captures):
    """The numbers of the accuracy page for a queryset of captures."""
    from platecam.models import PlateCapture

    counts = captures.exclude(review="").aggregate(
        plates=Count("pk"),
        accepted=Count("pk", filter=Q(auto_accepted=True)),
        waiting=Count("pk", filter=Q(review=PlateCapture.CHECK)),
        sample_right=Count("pk", filter=Q(sample_result=PlateCapture.RIGHT)),
        sample_wrong=Count("pk", filter=Q(sample_result=PlateCapture.WRONG)),
        sample_unclear=Count("pk", filter=Q(sample_result=PlateCapture.UNCLEAR)),
    )
    checked = counts["sample_right"] + counts["sample_wrong"]
    corrected = captures.filter(auto_accepted=True, review=PlateCapture.SETTLED)
    lowest = decide.lowest_share(counts["sample_right"], checked)
    return {
        **counts,
        "to_check": counts["plates"] - counts["accepted"],
        "corrected": sum(
            normalise_plate(raw) != key
            for raw, key in corrected.values_list("plate_raw", "plate_key")
        ),
        "accepted_share": _percent(counts["accepted"], counts["plates"]),
        "to_check_share": _percent(
            counts["plates"] - counts["accepted"], counts["plates"]
        ),
        "checked": checked,
        "right_share": _percent(counts["sample_right"], checked),
        "lowest_share": None if lowest is None else lowest * 100,
    }


def _percent(part, whole):
    return 100 * part / whole if whole else None
