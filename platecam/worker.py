"""
The plate-camera worker (specs/006-plate-cameras, R3): snapshot pulls first, then
OCR, through the durable queue in ``PlateCapture``. Runs in its own container
(``manage.py platecam_worker``); also callable from tests via ``run_once``.
"""

import io
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from PIL import Image

from platecam import snapshots
from platecam.ocr import OcrUnavailable, model_version, recognize_image
from platecam.plates import clean_plate, match_vehicle, normalise_plate

logger = logging.getLogger(__name__)

MAX_PULL_ATTEMPTS = 2
STALE_AFTER = timedelta(minutes=2)
# Imported at module level so tests can patch these two seams.
fetch_snapshot = snapshots.fetch_snapshot


def _claims():
    return _models().objects.entire()


def _models():
    from platecam.models import PlateCapture

    return PlateCapture


def _claim(state, next_state, order, filter_kwargs=None, bump_attempts=False):
    model = _models()
    query = _claims().filter(state=state)
    if filter_kwargs:
        query = query.filter(**filter_kwargs)
    with transaction.atomic():
        capture = query.select_for_update(skip_locked=True).order_by(*order).first()
        if capture is None:
            return None
        now = timezone.now()
        updates = {"state": next_state, "claimed_at": now}
        if bump_attempts:
            updates["attempts"] = capture.attempts + 1
        updated = _claims().filter(pk=capture.pk, state=state).update(**updates)
        if not updated:
            return None
        capture.state = next_state
        capture.claimed_at = now
        if bump_attempts:
            capture.attempts += 1
        return capture


def recover_stale(max_age=None):
    """Return rows abandoned by a dead worker to their queues (or fail them)."""
    model = _models()
    max_age = max_age or STALE_AFTER
    cutoff = timezone.now() - max_age
    stuck_pull = _claims().filter(state=model.PULLING, claimed_at__lt=cutoff)
    failed = 0
    for capture in list(stuck_pull):
        if capture.attempts >= MAX_PULL_ATTEMPTS:
            _claims().filter(pk=capture.pk, state=model.PULLING).update(
                state=model.FAILED,
                claimed_at=None,
                finished_at=timezone.now(),
                last_error="Interrupted while taking the photo.",
            )
            failed += 1
        else:
            _claims().filter(pk=capture.pk, state=model.PULLING).update(
                state=model.QUEUED, claimed_at=None
            )
    _claims().filter(state=model.OCR_RUNNING, claimed_at__lt=cutoff).update(
        state=model.OCR_QUEUED, claimed_at=None
    )
    return failed


def _process_pull(capture):
    """Fetch the snapshot, store the JPEG, queue OCR; bounded retry on failure."""
    model = _models()
    camera = capture.camera
    try:
        if camera is None:
            raise snapshots.SnapshotError("The camera was removed.")
        if not camera.enabled:
            raise snapshots.SnapshotError("The camera is disabled.")
        data = fetch_snapshot(camera)
        stamp = timezone.localtime(capture.event_at).strftime("%Y%m%d%H%M%S")
        capture.image.save(
            f"{capture.pk or 'cap'}-{stamp}.jpg", ContentFile(data), save=False
        )
    except Exception as error:
        message = str(error)[:500] or "The photo could not be taken."
        logger.info("Plate camera pull failed for capture %s: %s", capture.pk, message)
        if capture.attempts >= MAX_PULL_ATTEMPTS:
            _claims().filter(pk=capture.pk).update(
                state=model.FAILED,
                last_error=message,
                finished_at=timezone.now(),
                claimed_at=None,
            )
        else:
            _claims().filter(pk=capture.pk).update(
                state=model.QUEUED,
                last_error=message,
                claimed_at=None,
            )
        return
    capture.state = model.OCR_QUEUED
    capture.pulled_at = timezone.now()
    capture.claimed_at = None
    capture.last_error = ""
    capture.finished_at = None
    capture.save(
        update_fields=[
            "image",
            "state",
            "pulled_at",
            "claimed_at",
            "last_error",
            "finished_at",
        ]
    )


def _threshold():
    return float(getattr(settings, "HORILLA_PLATE_OCR_MIN_CONFIDENCE", 0.7))


def _save_crop(capture, box):
    if not box or not capture.image:
        return
    try:
        raw = capture.image.open("rb").read()
        capture.image.open("rb").close()
        with Image.open(io.BytesIO(raw)) as image:
            crop = image.convert("RGB").crop(box)
            buffer = io.BytesIO()
            crop.save(buffer, "JPEG", quality=90)
        stamp = timezone.localtime(capture.event_at).strftime("%Y%m%d%H%M%S")
        capture.crop.save(
            f"{capture.pk or 'cap'}-{stamp}-plate.jpg",
            ContentFile(buffer.getvalue()),
            save=False,
        )
    except Exception:
        logger.warning("Could not crop the plate of capture %s", capture.pk)


def _finish_ocr(capture, reading):
    model = _models()
    from platecam.models import PlateReading

    clean = clean_plate(reading.text)
    key = normalise_plate(clean)
    low = bool(clean) and float(reading.confidence or 0.0) < _threshold()
    state = model.SAVED if clean else model.NO_PLATE
    _save_crop(capture, reading.box)
    with transaction.atomic():
        PlateReading.objects.create(
            capture=capture,
            kind=PlateReading.KIND_OCR,
            plate=clean,
            plate_key=key,
            confidence=reading.confidence,
            model_version=reading.model_version or model_version(),
            raw=reading.raw or {},
        )
        capture.plate_raw = clean[:64]
        capture.plate = clean[:64]
        capture.plate_key = key[:64]
        capture.confidence = reading.confidence
        capture.ocr_model = (reading.model_version or model_version())[:100]
        capture.low_confidence = low
        capture.several_plates = bool(reading.several)
        capture.state = state
        capture.last_error = ""
        capture.claimed_at = None
        capture.finished_at = timezone.now()
        capture.corrected_by = None
        capture.corrected_at = None
        capture.vehicle = match_vehicle(capture)
        capture.save(
            update_fields=[
                "crop",
                "plate_raw",
                "plate",
                "plate_key",
                "confidence",
                "ocr_model",
                "low_confidence",
                "several_plates",
                "state",
                "last_error",
                "claimed_at",
                "finished_at",
                "corrected_by",
                "corrected_at",
                "vehicle",
            ]
        )


def _process_ocr(capture):
    model = _models()
    if not capture.image:
        _claims().filter(pk=capture.pk).update(
            state=model.FAILED,
            last_error="There is no photo to read.",
            finished_at=timezone.now(),
            claimed_at=None,
        )
        return
    try:
        source = capture.image.path
    except (NotImplementedError, ValueError):
        source = None
    try:
        if source:
            reading = recognize_image(source)
        else:
            with capture.image.open("rb") as handle:
                reading = recognize_image(handle.read())
    except OcrUnavailable as error:
        _claims().filter(pk=capture.pk).update(
            state=model.OCR_UNAVAILABLE,
            last_error=str(error)[:500] or "OCR is not available.",
            finished_at=timezone.now(),
            claimed_at=None,
        )
        return
    except Exception as error:
        logger.exception("Plate camera OCR failed for capture %s", capture.pk)
        _claims().filter(pk=capture.pk).update(
            state=model.FAILED,
            last_error=str(error)[:500] or "The plate could not be read.",
            finished_at=timezone.now(),
            claimed_at=None,
        )
        return
    _finish_ocr(capture, reading)


def run_once():
    """Process one job: a snapshot pull if any is waiting, else an OCR job."""
    model = _models()
    recover_stale()
    capture = _claim(
        model.QUEUED,
        model.PULLING,
        ("event_at", "pk"),
        filter_kwargs={"attempts__lt": MAX_PULL_ATTEMPTS},
        bump_attempts=True,
    )
    if capture is not None:
        _process_pull(capture)
        return True
    capture = _claim(
        model.OCR_QUEUED,
        model.OCR_RUNNING,
        ("pulled_at", "event_at", "pk"),
    )
    if capture is not None:
        _process_ocr(capture)
        return True
    return False


def run_until_idle(limit=None):
    """Drain every claimable capture (used by ``--once`` and tests)."""
    done = 0
    while limit is None or done < limit:
        if not run_once():
            break
        done += 1
    return done


def run_forever(stop_event=None, interval=None):
    """Loop until ``stop_event`` is set (or forever); poll every interval."""
    interval = (
        interval
        if interval is not None
        else float(getattr(settings, "HORILLA_PLATE_WORKER_INTERVAL", 1.0))
    )
    while True:
        if stop_event is not None and stop_event.is_set():
            return
        worked = False
        try:
            worked = run_once()
        except Exception:
            logger.exception("Plate camera worker loop failed")
        if not worked:
            if stop_event is not None:
                if stop_event.wait(interval):
                    return
            else:
                time.sleep(interval)
