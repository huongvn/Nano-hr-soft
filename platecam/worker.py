"""
The plate-camera worker (specs/006-plate-cameras, R3): snapshot pulls first, then
OCR, through the durable queue in ``PlateCapture``. Runs in its own container
(``manage.py platecam_worker``): several pull threads beside one OCR loop, so an
offline camera or a slow reading never delays another camera's photo. ``run_once``
does one job in the calling thread (``--once`` and tests).
"""

import io
import logging
import threading
import time
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import connections, transaction
from django.db.models import Count
from django.utils import timezone
from PIL import Image

from platecam import snapshots, streams, wake
from platecam.ocr import (
    OcrUnavailable,
    check_config,
    current_config,
    model_version,
    recognize_image,
)
from platecam.plates import clean_plate, match_vehicle, normalise_plate

logger = logging.getLogger(__name__)

MAX_PULL_ATTEMPTS = 2
PULL_THREADS = 8
# A camera that hangs may hold this many of them, never all.
PULLS_PER_CAMERA = 2
STREAM_CHECK_SECONDS = 5
STALE_AFTER = timedelta(minutes=2)
# Imported at module level so tests can patch these two seams.
fetch_snapshot = snapshots.fetch_snapshot
# Set whenever there may be a photo to take or to read.
work = wake.Signal()


def _claims():
    return _models().objects.entire()


def _models():
    from platecam.models import PlateCapture

    return PlateCapture


def _claim(
    state, next_state, order, filter_kwargs=None, bump_attempts=False, skip_cameras=()
):
    query = _claims().filter(state=state)
    if skip_cameras:
        query = query.exclude(camera__in=skip_cameras)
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


def _busy_cameras():
    """Cameras with as many photos under way as one camera may have."""
    timeout = float(getattr(settings, "HORILLA_PLATE_SNAPSHOT_TIMEOUT", 5.0))
    since = timezone.now() - timedelta(seconds=2 * timeout)
    return list(
        _claims()
        .filter(state=_models().PULLING, claimed_at__gte=since, camera__isnull=False)
        .order_by()
        .values("camera")
        .annotate(count=Count("pk"))
        .filter(count__gte=PULLS_PER_CAMERA)
        .values_list("camera", flat=True)
    )


def _too_late(capture):
    """Seconds count from when the app got the event, whatever the terminal's clock."""
    from platecam.signals import maximum_delay

    created = _claims().values_list("created_at", flat=True).get(pk=capture.pk)
    return (timezone.now() - created).total_seconds() > maximum_delay()


def _process_pull(capture):
    """Fetch the snapshot, store the JPEG, queue OCR; bounded retry on failure."""
    from platecam.signals import DELAY_REASON, LATE_REASON, is_late

    model = _models()
    reason = ""
    if is_late(capture.event_at):
        reason = LATE_REASON
    elif _too_late(capture):
        reason = DELAY_REASON
    if reason:
        # The worker was down or behind: a photo taken now would show another
        # vehicle (FR-008).
        _claims().filter(pk=capture.pk).update(
            state=model.SKIPPED,
            last_error=str(reason),
            finished_at=timezone.now(),
            claimed_at=None,
        )
        return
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
        # Out of time as well: a second try would only be skipped.
        if capture.attempts >= MAX_PULL_ATTEMPTS or _too_late(capture):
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
    return current_config().min_confidence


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


def run_pull_once():
    """Take one waiting photo; False when none is waiting."""
    model = _models()
    capture = _claim(
        model.QUEUED,
        model.PULLING,
        ("event_at", "pk"),
        filter_kwargs={"attempts__lt": MAX_PULL_ATTEMPTS},
        bump_attempts=True,
        skip_cameras=_busy_cameras(),
    )
    if capture is None:
        return False
    _process_pull(capture)
    work.set()  # a photo to read, or this camera is free again
    return True


def run_ocr_once():
    """Read one waiting photo; False when none is waiting."""
    model = _models()
    capture = _claim(
        model.OCR_QUEUED,
        model.OCR_RUNNING,
        ("pulled_at", "event_at", "pk"),
    )
    if capture is None:
        return False
    _process_ocr(capture)
    return True


def run_once():
    """Process one job: a snapshot pull if any is waiting, else an OCR job."""
    recover_stale()
    return run_pull_once() or run_ocr_once()


def run_until_idle(limit=None):
    """Drain every claimable capture (used by ``--once`` and tests)."""
    done = 0
    while limit is None or done < limit:
        if not run_once():
            break
        done += 1
    return done


def _loop(step, stop_event, interval):
    """
    Repeat ``step`` until stopped. Without a job it waits for ``work``, or ``interval``
    in case a wake-up was lost. The database connection stays open between jobs.
    """
    try:
        while not stop_event.is_set():
            worked = False
            seen = work.count
            try:
                worked = step()
            except Exception:
                logger.exception("Plate camera worker loop failed")
                connections.close_all()
                stop_event.wait(interval)
            if not worked:
                work.wait(seen, interval)
    finally:
        connections.close_all()


def streamed_cameras():
    """RTSP cameras an event can ask for: their streams stay open."""
    from platecam.models import PlateCamera

    return list(
        PlateCamera.objects.entire()
        .filter(mode=PlateCamera.MODE_RTSP, enabled=True, pairings__enabled=True)
        .distinct()
    )


def _look_after():
    """Everything that is not a job: stale rows and the list of open streams."""
    recover_stale()
    streams.keep(streamed_cameras())
    return False


def _maintain(stop_event):
    try:
        while not stop_event.is_set():
            try:
                _look_after()
            except Exception:
                logger.exception("Plate camera upkeep failed")
                connections.close_all()
            stop_event.wait(STREAM_CHECK_SECONDS)
    finally:
        streams.stop_all()
        connections.close_all()


def _load_model():
    """The first photo must not wait for the model."""
    started = time.monotonic()
    try:
        check_config(current_config())
        logger.info("Plate models loaded in %.1f s", time.monotonic() - started)
    except Exception as error:
        logger.warning("Plate models are not loaded yet: %s", error)


def run_forever(stop_event=None, interval=None):
    """Run the pull threads and the single OCR loop until ``stop_event`` is set."""
    stop_event = stop_event or threading.Event()
    if interval is None:
        interval = float(getattr(settings, "HORILLA_PLATE_WORKER_INTERVAL", 1.0))
    # Daemon threads: an interrupted pull is requeued by recover_stale().
    for number in range(PULL_THREADS):
        threading.Thread(
            target=_loop,
            args=(run_pull_once, stop_event, interval),
            name=f"platecam-pull-{number + 1}",
            daemon=True,
        ).start()
    for target, args in (
        (wake.listen, (work, stop_event)),
        (_maintain, (stop_event,)),
    ):
        threading.Thread(target=target, args=args, daemon=True).start()
    _load_model()
    _loop(run_ocr_once, stop_event, interval)
