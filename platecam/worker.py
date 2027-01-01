"""
The plate-camera worker (specs/006-plate-cameras, R3): snapshot pulls first, then
OCR, through the durable queue in ``PlateCapture``. Runs in its own container
(``manage.py platecam_worker``): several pull threads beside one OCR loop, so an
offline camera or a slow reading never delays another camera's photo. ``run_once``
does one job in the calling thread (``--once`` and tests).

More photos of the same recognition (specs/008-plate-accuracy, R3 to R5) are taken by
threads of their own from a list in memory, and read until the plate is settled.
"""

import heapq
import io
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import connections, transaction
from django.db.models import Count
from django.utils import timezone
from PIL import Image

from platecam import decide, snapshots, streams, wake
from platecam.ocr import (
    OcrReading,
    OcrUnavailable,
    WayReading,
    check_config,
    current_config,
    recognize_image,
)
from platecam.plates import clean_plate, match_vehicle, normalise_plate
from platecam.review import drop_more_photos, own_plates, suggest_plate

logger = logging.getLogger(__name__)

MAX_PULL_ATTEMPTS = 2
PULL_THREADS = 8
# A camera that hangs may hold this many of them, never all.
PULLS_PER_CAMERA = 2
MORE_THREADS = 4
MORE_EVERY = 0.3  # seconds between two photos of a recognition
MORE_TIMEOUT = 2.0  # a slow camera must not hold up a plate already read
GIVE_WAY = 0.05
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
    # The list of photos to take is lost when the worker stops: use those taken.
    overdue = timezone.now() - timedelta(seconds=_maximum_delay() + 2 * MORE_TIMEOUT)
    _claims().filter(state=model.MORE, pulled_at__lt=overdue).update(
        state=model.OCR_QUEUED, photos_done=True
    )
    return failed


def _maximum_delay():
    from platecam.signals import maximum_delay

    return maximum_delay()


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
    created = _claims().values_list("created_at", flat=True).get(pk=capture.pk)
    return (timezone.now() - created).total_seconds() > _maximum_delay()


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
    started = time.monotonic()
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
    wanted = _photos_wanted()
    saved = (
        _claims()
        .filter(pk=capture.pk, state=model.PULLING)
        .update(
            image=capture.image.name,
            state=model.OCR_QUEUED,
            pulled_at=timezone.now(),
            photos_done=wanted < 2,
            photo_number=1,
            claimed_at=None,
            last_error="",
            finished_at=None,
        )
    )
    if not saved:  # settled by a person or given up in the meantime
        capture.image.delete(save=False)
    elif wanted > 1:
        more.add(_MorePhoto(started + MORE_EVERY, capture.pk, 2, wanted, data))


def _photos_wanted():
    from platecam.models import PlateOcrSettings

    return PlateOcrSettings.load().photos


# -- more photos of the same recognition --------------------------------------------


@dataclass(order=True)
class _MorePhoto:
    due: float  # time.monotonic()
    capture: int = field(compare=False)
    number: int = field(compare=False)
    wanted: int = field(compare=False)
    previous: bytes = field(compare=False, repr=False)


class _MoreList:
    """The photos still to take, soonest first."""

    def __init__(self):
        self._jobs = []
        self._changed = threading.Condition()

    def add(self, job):
        with self._changed:
            heapq.heappush(self._jobs, job)
            self._changed.notify()

    def take(self, timeout):
        """The next photo that is due, or None when none is due in time."""
        until = time.monotonic() + timeout
        with self._changed:
            while True:
                now = time.monotonic()
                if self._jobs and self._jobs[0].due <= now:
                    return heapq.heappop(self._jobs)
                wake_at = min([until] + [job.due for job in self._jobs[:1]])
                if now >= until:
                    return None
                self._changed.wait(wake_at - now)

    def clear(self):
        with self._changed:
            self._jobs.clear()

    def __len__(self):
        return len(self._jobs)


more = _MoreList()
# Cameras an extra photo is being taken from: one at a time each.
_more_cameras = set()
_more_lock = threading.Lock()


def _still_open(capture):
    """The plate is not settled yet, so another photo can help."""
    model = _models()
    return not capture.photos_done and capture.state in (
        model.OCR_QUEUED,
        model.OCR_RUNNING,
        model.MORE,
    )


def _add_photo(pk, number, data, last):
    """Store an extra photo, or only that there are no more, and have it read."""
    from platecam.models import PlatePhoto

    model = _models()
    photo = None
    if data:
        photo = PlatePhoto(capture_id=pk, number=number)
        photo.image.save(f"{pk}-{number}.jpg", ContentFile(data), save=False)
    with transaction.atomic():
        capture = _claims().select_for_update(of=("self",)).filter(pk=pk).first()
        wanted = capture is not None and _still_open(capture)
        if wanted:
            if photo:
                photo.save(force_insert=True)
            changes = {"photos_done": last}
            if capture.state == model.MORE and (photo or last):
                changes["state"] = model.OCR_QUEUED
            _claims().filter(pk=pk).update(**changes)
    if photo and not wanted:
        photo.image.delete(save=False)
    work.set()
    return wanted


def _first_photo_waits(camera):
    model = _models()
    return (
        _claims()
        .filter(camera=camera, state__in=(model.QUEUED, model.PULLING))
        .exists()
    )


def run_more_once(timeout=0.0):
    """Take one extra photo that is due; False when none is within ``timeout``."""
    job = more.take(timeout)
    if job is None:
        return False
    capture = _claims().select_related("camera").filter(pk=job.capture).first()
    if capture is None or not _still_open(capture):
        return True
    camera = capture.camera
    if camera is None or not camera.enabled or _too_late(capture):
        _add_photo(job.capture, job.number, None, last=True)
        return True
    with _more_lock:
        busy = camera.pk in _more_cameras
        if not busy:
            _more_cameras.add(camera.pk)
    if busy or _first_photo_waits(camera):
        # The first photo of another recognition matters more (FR-006).
        if not busy:
            _release(camera)
        job.due = time.monotonic() + GIVE_WAY
        more.add(job)
        return True
    started = time.monotonic()
    try:
        data = fetch_snapshot(camera, timeout=MORE_TIMEOUT)
    except Exception as error:
        logger.info("No photo %s for capture %s: %s", job.number, job.capture, error)
        _add_photo(job.capture, job.number, None, last=True)
        return True
    finally:
        _release(camera)
    last = job.number >= job.wanted
    same = data == job.previous  # the camera has nothing newer
    if _add_photo(job.capture, job.number, None if same else data, last) and not last:
        job.number += 1
        job.due = started + MORE_EVERY
        job.previous = data
        more.add(job)
    return True


def _release(camera):
    with _more_lock:
        _more_cameras.discard(camera.pk)


# -- reading ------------------------------------------------------------------------


def _save_crop(capture, image, box):
    if not box:
        return
    try:
        with image.open("rb") as handle, Image.open(handle) as photo:
            crop = photo.convert("RGB").crop(tuple(box))
        buffer = io.BytesIO()
        crop.save(buffer, "JPEG", quality=90)
        old = capture.crop.name
        stamp = timezone.localtime(capture.event_at).strftime("%Y%m%d%H%M%S")
        capture.crop.save(
            f"{capture.pk or 'cap'}-{stamp}-plate.jpg",
            ContentFile(buffer.getvalue()),
            save=False,
        )
        if old:
            capture.crop.storage.delete(old)
    except Exception:
        logger.warning("Could not crop the plate of capture %s", capture.pk)


def _images(capture):
    """{number: image} of every photo kept for a capture."""
    images = {photo.number: photo.image for photo in capture.more_photos.all()}
    if capture.image:
        images[capture.photo_number] = capture.image
    return dict(sorted(images.items()))


def _readings(capture):
    """{number: [readings]} of this round."""
    from platecam.models import PlateReading

    found = {}
    for reading in capture.readings.filter(
        kind=PlateReading.KIND_OCR,
        round=capture.reading_round,
        photo_number__isnull=False,
    ):
        found.setdefault(reading.photo_number, []).append(reading)
    return found


def _read(image):
    try:
        source = image.path
    except (NotImplementedError, ValueError):
        source = None
    if source:
        return recognize_image(source)
    with image.open("rb") as handle:
        return recognize_image(handle.read())


def _store(capture, number, reading):
    """One row per way of reading, so that the decision can be explained later."""
    from platecam.models import PlateReading

    raw = {
        **(reading.raw or {}),
        "box": reading.box and list(reading.box),
        "several": bool(reading.several),
    }
    if reading.missing:
        raw["missing"] = reading.missing[:300]
    rows = []
    for way in reading.ways:
        plate = clean_plate(way.text)
        rows.append(
            PlateReading(
                capture=capture,
                kind=PlateReading.KIND_OCR,
                plate=plate,
                plate_key=normalise_plate(plate),
                confidence=way.confidence,
                model_version=way.model_version[:100],
                photo_number=number,
                round=capture.reading_round,
                raw=raw,
            )
        )
    return PlateReading.objects.bulk_create(rows)


def _finish(capture, readings, limit):
    """Decide on the plate and keep only what is still needed."""
    model = _models()
    decision = decide.combine(readings, limit)
    with transaction.atomic():
        capture = (
            _claims().select_for_update(of=("self",)).filter(pk=capture.pk).first()
        )
        if capture is None or capture.state != model.OCR_RUNNING:
            return  # settled by a person in the meantime
        now = timezone.now()
        photos = {photo.number: photo for photo in capture.more_photos.all()}
        shown = decision.photo if decision else min(readings, default=1)
        capture.several_plates = any(
            row.raw.get("several") for row in readings.get(shown, [])
        )
        if shown in photos:
            # The best photo and the present one change places.
            photo = photos[shown]
            capture.image.name, photo.image.name = photo.image.name, capture.image.name
            capture.photo_number, photo.number = photo.number, capture.photo_number
            photo.save(update_fields=["image", "number"])
        best = decision.best if decision else None
        capture.plate_raw = capture.plate = best.plate if best else ""
        capture.plate_key = best.plate_key if best else ""
        capture.confidence = best.confidence if best else None
        rows = readings.get(shown, [])
        capture.ocr_model = " + ".join(dict.fromkeys(r.model_version for r in rows))[
            :100
        ]
        capture.review = capture.suggested_plate = ""
        capture.review_reasons = []
        if decision:
            reasons = list(decision.reasons)
            capture.suggested_plate = suggest_plate(capture)
            if capture.suggested_plate:
                reasons.append(decide.REGISTERED)
            certain = decision.accepted and not capture.suggested_plate
            capture.review = model.ACCEPTED if certain else model.CHECK
            capture.review_reasons = reasons
            box = next((row.raw.get("box") for row in rows if row.raw.get("box")), None)
            _save_crop(capture, capture.image, box)
        capture.auto_accepted = capture.review == model.ACCEPTED
        capture.sample_result = ""
        capture.state = model.SAVED if decision else model.NO_PLATE
        capture.photos_done = True
        capture.last_error = ""
        capture.claimed_at = None
        capture.finished_at = now
        capture.corrected_by = capture.corrected_at = None
        capture.vehicle = match_vehicle(capture)
        capture.save()
    if not capture.needs_checking:
        drop_more_photos(capture)


def _give_up(capture, state, message):
    _claims().filter(pk=capture.pk, state=_models().OCR_RUNNING).update(
        state=state,
        last_error=message,
        finished_at=timezone.now(),
        photos_done=True,
        claimed_at=None,
    )


def _wait_for_more(capture):
    """
    Leave the capture until its next photo; False when there is one to read already,
    or when no more will come.
    """
    model = _models()
    with transaction.atomic():
        now = _claims().select_for_update(of=("self",)).filter(pk=capture.pk).first()
        if now is None or now.state != model.OCR_RUNNING:
            return True
        if now.photos_done or set(_images(now)) - set(_readings(now)):
            return False
        _claims().filter(pk=now.pk).update(state=model.MORE, claimed_at=None)
    return True


def _is_settled(decision, reading, own):
    """No other photo is needed (008, R4)."""
    if decision is None:
        # An empty lane: whatever comes next is not this person's vehicle.
        return reading.raw.get("found") == 0
    # The person's own registered plate vouches for the reading like a second photo.
    return decision.final or (decision.accepted and decision.best.plate_key in own)


def _process_ocr(capture):
    """Read photo after photo until they settle the plate or none is left."""
    model = _models()
    if not capture.image:
        _give_up(capture, model.FAILED, "There is no photo to read.")
        return
    limit = current_config().min_confidence
    readings = _readings(capture)
    own = own_plates(capture)
    while True:
        waiting = {n: i for n, i in _images(capture).items() if n not in readings}
        if not waiting:
            if _wait_for_more(capture):
                return
            if not set(_images(capture)) - set(readings):
                break
            continue
        number, image = next(iter(waiting.items()))
        try:
            reading = _read(image)
        except OcrUnavailable as error:
            message = str(error)[:500] or "OCR is not available."
            _give_up(capture, model.OCR_UNAVAILABLE, message)
            return
        except Exception as error:
            if number == capture.photo_number:
                logger.exception("Plate camera OCR failed for capture %s", capture.pk)
                message = str(error)[:500] or "The plate could not be read."
                _give_up(capture, model.FAILED, message)
                return
            logger.warning("Photo %s of capture %s is unreadable", number, capture.pk)
            reading = OcrReading(ways=[WayReading(), WayReading()])
        readings[number] = _store(capture, number, reading)
        if _is_settled(decide.combine(readings, limit), reading, own):
            break
    _finish(capture, readings, limit)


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
    """Process one job: a first photo if any is waiting, else OCR, else another photo."""
    recover_stale()
    # Waits for the next photo of a recognition when nothing else is left to do.
    return run_pull_once() or run_ocr_once() or run_more_once(_until_next())


def _until_next():
    return MORE_EVERY if len(more) else 0.0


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


def _more_loop(stop_event, interval):
    try:
        while not stop_event.is_set():
            try:
                run_more_once(interval)
            except Exception:
                logger.exception("Taking another plate photo failed")
                connections.close_all()
                stop_event.wait(interval)
    finally:
        connections.close_all()


def _load_model():
    """The first photo must not wait for the model."""
    started = time.monotonic()
    try:
        missing = check_config(current_config())
        if missing:
            logger.warning("Plates are read in one way only: %s", missing)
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
    for number in range(MORE_THREADS):
        threading.Thread(
            target=_more_loop,
            args=(stop_event, interval),
            name=f"platecam-more-{number + 1}",
            daemon=True,
        ).start()
    for target, args in (
        (wake.listen, (work, stop_event)),
        (_maintain, (stop_event,)),
    ):
        threading.Thread(target=target, args=args, daemon=True).start()
    _load_model()
    _loop(run_ocr_once, stop_event, interval)
