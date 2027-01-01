"""Worker queue, pull, OCR states, retries and recovery (T011)."""

import os
import threading
from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from horilla.testkit.factories import make_company
from platecam import worker
from platecam.models import PlateCapture, PlateReading, PlateVehicle
from platecam.ocr import OcrUnavailable
from platecam.snapshots import SnapshotError

from .fixtures import (
    jpeg_bytes,
    make_camera,
    make_log,
    make_pairing,
    make_terminal,
    make_vehicle,
    ocr_reading,
    temp_media,
)


class WorkerBase(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Worker Ltd")
        self.terminal = make_terminal("WORK-FID", company=self.company)
        self.camera = make_camera("Gate", self.company)
        make_pairing(self.camera, self.terminal, "recognition")

    def make_capture(self, user_id="1001"):
        make_log(self.terminal, user_id=user_id)
        return PlateCapture.objects.order_by("pk").last()

    def snapshot_ok(self, data=None):
        return patch(
            "platecam.worker.fetch_snapshot", return_value=data or jpeg_bytes()
        )

    def ocr_ok(self, **kwargs):
        defaults = {
            "text": "30A-123.45",
            "confidence": 0.93,
            "box": (0, 0, 60, 30),
            "several": False,
            "model_version": "vn-2026.1",
        }
        defaults.update(kwargs)
        return patch(
            "platecam.worker.recognize_image",
            return_value=ocr_reading(**defaults),
        )


class PullTests(WorkerBase):
    def test_pull_saves_the_jpeg_and_queues_ocr(self):
        capture = self.make_capture()
        with self.snapshot_ok() as fetch:
            self.assertTrue(worker.run_once())
        fetch.assert_called_once()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "ocr_queued")
        self.assertTrue(capture.image.name.startswith("platecam/captures/"))
        self.assertTrue(os.path.exists(capture.image.path))
        self.assertIsNotNone(capture.pulled_at)
        self.assertEqual(capture.attempts, 1)

    def test_pull_failure_retries_once_then_fails(self):
        capture = self.make_capture()
        with patch(
            "platecam.worker.fetch_snapshot",
            side_effect=SnapshotError("The camera did not answer."),
        ):
            self.assertTrue(worker.run_once())
            capture.refresh_from_db()
            self.assertEqual((capture.state, capture.attempts), ("queued", 1))
            self.assertIn("did not answer", capture.last_error)
            self.assertTrue(worker.run_once())
            capture.refresh_from_db()
            self.assertEqual((capture.state, capture.attempts), ("failed", 2))
            self.assertFalse(worker.run_once())

    def test_pull_before_ocr_priority(self):
        first = self.make_capture("1001")
        second = self.make_capture("1002")
        with self.snapshot_ok():
            self.assertTrue(worker.run_once())
            self.assertTrue(worker.run_once())
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.state, second.state), ("ocr_queued", "ocr_queued"))

    def test_claim_is_exclusive(self):
        capture = self.make_capture()
        claimed = worker._claim(
            PlateCapture.QUEUED,
            PlateCapture.PULLING,
            ("pk",),
            bump_attempts=True,
        )
        self.assertEqual(claimed.pk, capture.pk)
        self.assertIsNone(
            worker._claim(
                PlateCapture.QUEUED,
                PlateCapture.PULLING,
                ("pk",),
                bump_attempts=True,
            )
        )

    def test_stale_recovery(self):
        capture = self.make_capture()
        old = timezone.now() - timedelta(minutes=5)
        PlateCapture.objects.filter(pk=capture.pk).update(
            state="pulling", claimed_at=old, attempts=1
        )
        worker.recover_stale()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "queued")
        PlateCapture.objects.filter(pk=capture.pk).update(
            state="pulling", claimed_at=old, attempts=2
        )
        worker.recover_stale()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "failed")
        self.assertIn("Interrupted", capture.last_error)


class OcrTests(WorkerBase):
    def test_ocr_saves_plate_reading_crop_and_matches_vehicle(self):
        vehicle = make_vehicle(self.company, "30A-123.45")
        capture = self.make_capture()
        with self.snapshot_ok(), self.ocr_ok():
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(
            (
                capture.state,
                capture.plate,
                capture.plate_key,
                capture.ocr_model,
                capture.vehicle_id,
                capture.review,
            ),
            (
                "saved",
                "30A-123.45",
                "30A12345",
                "vn-2026.1 + vn-second",
                vehicle.pk,
                "accepted",
            ),
        )
        self.assertAlmostEqual(capture.confidence, 0.93)
        self.assertTrue(capture.crop.name.startswith("platecam/crops/"))
        self.assertTrue(os.path.exists(capture.crop.path))
        reading = PlateReading.objects.earliest("pk")
        self.assertEqual(
            (reading.kind, reading.plate, reading.model_version),
            ("ocr", "30A-123.45", "vn-2026.1"),
        )

    def test_low_confidence_is_flagged_and_not_matched(self):
        make_vehicle(self.company, "30A-123.45")
        capture = self.make_capture()
        with self.snapshot_ok(), self.ocr_ok(confidence=0.5):
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "saved")
        self.assertEqual((capture.review, capture.review_reasons), ("check", ["low"]))
        self.assertIsNone(capture.vehicle_id)

    def test_several_plates_flag(self):
        capture = self.make_capture()
        with self.snapshot_ok(), self.ocr_ok(several=True):
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertTrue(capture.several_plates)

    def test_no_plate_read_still_saves_photo(self):
        capture = self.make_capture()
        with self.snapshot_ok(), self.ocr_ok(text="", confidence=0.0, box=None):
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "no_plate")
        self.assertEqual(capture.plate, "")
        self.assertTrue(os.path.exists(capture.image.path))
        self.assertIsNone(capture.crop.name or None)

    def test_ocr_unavailable_keeps_the_photo(self):
        capture = self.make_capture()
        with self.snapshot_ok(), patch(
            "platecam.worker.recognize_image",
            side_effect=OcrUnavailable("The OCR engine is not installed."),
        ):
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "ocr_unavailable")
        self.assertIn("not installed", capture.last_error)
        self.assertTrue(os.path.exists(capture.image.path))
        self.assertFalse(PlateReading.objects.exists())

    def test_ocr_error_fails_and_keeps_the_photo(self):
        capture = self.make_capture()
        with self.snapshot_ok(), patch(
            "platecam.worker.recognize_image", side_effect=RuntimeError("crash")
        ):
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "failed")
        self.assertIn("crash", capture.last_error)
        self.assertTrue(os.path.exists(capture.image.path))

    def test_ocr_without_photo_fails(self):
        capture = self.make_capture()
        PlateCapture.objects.filter(pk=capture.pk).update(state="ocr_queued")
        self.assertTrue(worker.run_once())
        capture.refresh_from_db()
        self.assertEqual(capture.state, "failed")
        self.assertIn("no photo", capture.last_error.lower())


class LateQueueTests(WorkerBase):
    """A capture that waited past the window would show the wrong vehicle (FR-008)."""

    def test_old_queued_capture_is_skipped_not_photographed(self):
        capture = self.make_capture()
        PlateCapture.objects.filter(pk=capture.pk).update(
            event_at=timezone.now() - timedelta(minutes=10)
        )
        with self.snapshot_ok() as fetch:
            self.assertTrue(worker.run_once())
        fetch.assert_not_called()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "skipped")
        self.assertIn("older than the capture window", capture.last_error)
        self.assertIsNotNone(capture.finished_at)

    def test_old_photo_is_still_read(self):
        capture = self.make_capture()
        with self.snapshot_ok():
            worker.run_once()
        PlateCapture.objects.filter(pk=capture.pk).update(
            event_at=timezone.now() - timedelta(minutes=10)
        )
        with self.ocr_ok():
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "saved")


class ParallelLoopTests(SimpleTestCase):
    """A slow OCR or an offline camera never holds up another camera (FR-020)."""

    def test_pulls_go_on_while_ocr_and_one_camera_are_stuck(self):
        stop, release, pulled = (threading.Event() for _ in range(3))
        ocr_started = threading.Event()
        calls = iter(range(1000))
        ocr_threads = set()

        def pull():
            call = next(calls)
            if call == 0:
                release.wait(10)  # the offline camera
                return True
            if call == 1:
                ocr_started.wait(10)
                pulled.set()
                return True
            return False

        def read():
            ocr_threads.add(threading.get_ident())
            ocr_started.set()
            release.wait(10)
            return False

        with patch("platecam.worker.run_pull_once", side_effect=pull), patch(
            "platecam.worker.run_ocr_once", side_effect=read
        ), patch("platecam.worker._look_after"), patch(
            "platecam.worker._load_model"
        ), patch(
            "platecam.worker.wake.listen"
        ), patch(
            "platecam.worker.connections"
        ):
            loop = threading.Thread(
                target=worker.run_forever, kwargs={"stop_event": stop, "interval": 0.01}
            )
            loop.start()
            try:
                self.assertTrue(pulled.wait(5))
            finally:
                stop.set()
                release.set()
                loop.join(10)
        self.assertFalse(loop.is_alive())
        self.assertEqual(len(ocr_threads), 1)
