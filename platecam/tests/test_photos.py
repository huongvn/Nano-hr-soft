"""Several photos of one recognition (specs/008-plate-accuracy, US2)."""

import os
import time
from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from horilla.testkit.factories import make_employee
from platecam import worker
from platecam.models import PlateCapture, PlateOcrSettings, PlatePhoto, PlateReading
from platecam.ocr import OcrUnavailable
from platecam.review import settle
from platecam.snapshots import SnapshotError

from .fixtures import jpeg_bytes, make_vehicle, ocr_reading
from .test_worker import WorkerBase

GOOD, OTHER = "59T1-608.11", "51K-387.96"
BLANK = {"text": "", "confidence": 0.0}


class PhotosBase(WorkerBase):
    """Every photo differs; ``plates`` are read from them in the order taken."""

    def run_all(self, *plates, camera=None):
        shots = [jpeg_bytes((40 * n, 90, 200)) for n in range(1, 6)]
        self.fetched = []
        self.read = []

        def fetch(_camera, timeout=None):
            self.fetched.append(time.monotonic())
            answer = shots[len(self.fetched) - 1]
            if camera and len(self.fetched) > 1:
                answer = camera(len(self.fetched), answer)
            return answer

        def read(source):
            with open(source, "rb") as handle:
                self.read.append(shots.index(handle.read()) + 1)
            answer = plates[self.read[-1] - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer

        with patch("platecam.worker.fetch_snapshot", side_effect=fetch), patch(
            "platecam.worker.recognize_image", side_effect=read
        ):
            worker.run_until_idle(limit=50)

    def files(self):
        root = os.path.join(self.media, "platecam", "captures")
        return sorted(n for _d, _s, names in os.walk(root) for n in names)

    def setUp(self):
        super().setUp()
        from django.conf import settings

        self.media = settings.MEDIA_ROOT
        self.capture = self.make_capture()
        self.employee = make_employee(company=self.company, email="lan@photos.test")

    def result(self):
        self.capture.refresh_from_db()
        capture = self.capture
        return capture.state, capture.plate, capture.review, capture.photo_number


class CombineTests(PhotosBase):
    def test_two_sure_photos_are_enough(self):
        make_vehicle(self.company, GOOD)
        self.run_all(ocr_reading(GOOD), ocr_reading(GOOD), AssertionError())
        self.assertEqual(self.result(), ("saved", GOOD, "accepted", 1))
        self.assertIsNotNone(self.capture.vehicle)
        self.assertTrue(self.capture.auto_accepted)
        self.assertEqual(self.read, [1, 2])
        self.assertEqual(
            list(PlateReading.objects.values_list("photo_number", "model_version")),
            [(1, "vn-1"), (1, "vn-second"), (2, "vn-1"), (2, "vn-second")],
        )

    def test_the_best_photo_is_kept_and_the_others_deleted(self):
        glare = ocr_reading(GOOD, 0.75, second="59T1-608.17", box=(0, 0, 20, 10))
        best = ocr_reading(GOOD, 0.97, box=(0, 0, 40, 20))
        self.run_all(glare, best, ocr_reading(GOOD, 0.8))
        self.assertEqual(self.result(), ("saved", GOOD, "accepted", 2))
        with self.capture.image.open("rb") as handle:
            self.assertEqual(handle.read(), jpeg_bytes((80, 90, 200)))
        self.assertEqual(self.files(), [os.path.basename(self.capture.image.name)])
        self.assertFalse(PlatePhoto.objects.exists())
        self.assertTrue(self.capture.crop)

    def test_photos_are_kept_while_the_plate_needs_checking(self):
        unsure = ocr_reading(GOOD, second="59T1-608.17")
        self.run_all(unsure, unsure, unsure)
        self.assertEqual(self.result(), ("saved", GOOD, "check", 1))
        self.assertEqual(self.capture.review_reasons, ["differ"])
        self.assertEqual(len(self.files()), 3)
        settle(self.capture, GOOD, None)
        self.assertEqual(len(self.files()), 1)

    def test_the_next_vehicle_is_never_accepted(self):
        make_vehicle(self.company, OTHER)
        self.run_all(ocr_reading(GOOD), ocr_reading(OTHER), ocr_reading(OTHER))
        self.assertEqual(self.result(), ("saved", GOOD, "check", 1))
        self.assertEqual(self.capture.review_reasons, ["vehicles"])
        self.assertIsNone(self.capture.vehicle)

    def test_the_persons_own_plate_needs_no_second_photo(self):
        make_vehicle(
            self.company, GOOD, make_employee(company=self.company, email="x@p")
        )
        self.run_all(ocr_reading(GOOD), ocr_reading(GOOD))
        self.assertEqual(self.read, [1, 2])  # somebody else's
        self.capture = self.make_capture("1002")
        make_vehicle(self.company, OTHER, self.employee)
        PlateCapture.objects.filter(pk=self.capture.pk).update(employee=self.employee)
        self.run_all(ocr_reading(OTHER), AssertionError())
        self.assertEqual(self.read, [1])
        self.assertEqual(self.result(), ("saved", OTHER, "accepted", 1))
        self.assertEqual(len(self.fetched), 1)

    def test_an_empty_lane_is_not_photographed_again(self):
        """The next vehicle may be in the second photo."""
        self.run_all(ocr_reading(raw={"found": 0}, **BLANK), ocr_reading(OTHER))
        self.assertEqual(self.result(), ("no_plate", "", "", 1))
        self.assertEqual((self.read, len(self.fetched)), ([1], 1))

    def test_no_plate_in_any_photo_keeps_one(self):
        nothing = ocr_reading(**BLANK)
        self.run_all(nothing, nothing, nothing)
        self.assertEqual(self.result(), ("no_plate", "", "", 1))
        self.assertEqual(len(self.files()), 1)

    def test_an_unreadable_extra_photo_is_passed_over(self):
        self.run_all(ocr_reading(GOOD), RuntimeError("bad"), ocr_reading(GOOD))
        self.assertEqual(self.result(), ("saved", GOOD, "accepted", 1))

    def test_ocr_that_stops_working_keeps_every_photo(self):
        self.run_all(*[OcrUnavailable("gone")] * 3)
        self.assertEqual(self.result()[0], "ocr_unavailable")
        self.assertTrue(self.capture.photos_done)
        self.assertGreaterEqual(len(self.files()), 1)


class TakingTests(PhotosBase):
    def wanted(self, number):
        row = PlateOcrSettings.load()
        row.photos = number
        row.save()

    def test_as_many_photos_as_set(self):
        self.capture.delete()
        for number in (1, 2, 5):
            self.wanted(number)
            self.capture = self.make_capture(str(number))
            self.run_all(*[ocr_reading(GOOD, second="59T1-608.17")] * 5)
            self.assertEqual(len(self.fetched), number)

    def test_a_camera_that_fails_after_the_first_photo(self):
        def broken(number, data):
            raise SnapshotError("The camera did not answer in time.")

        self.run_all(ocr_reading(GOOD), camera=broken)
        self.assertEqual(self.result(), ("saved", GOOD, "accepted", 1))
        self.assertEqual((len(self.fetched), self.capture.last_error), (2, ""))

    def test_the_same_picture_again_is_not_another_photo(self):
        self.run_all(ocr_reading(GOOD), camera=lambda n, d: jpeg_bytes((40, 90, 200)))
        self.assertEqual(self.result(), ("saved", GOOD, "accepted", 1))
        self.assertEqual((len(self.fetched), self.read), (3, [1]))

    def test_no_photo_after_the_time_limit(self):
        def slow(number, data):
            PlateCapture.objects.filter(pk=self.capture.pk).update(
                created_at=timezone.now() - timedelta(seconds=4)
            )
            return data

        unsure = ocr_reading(GOOD, second="59T1-608.17")
        self.run_all(unsure, unsure, unsure, camera=slow)
        self.assertEqual(len(self.fetched), 2)
        self.assertEqual(self.result()[0], "saved")

    def test_gives_way_to_the_first_photo_of_somebody_else(self):
        with self.snapshot_ok() as fetch:
            worker.run_pull_once()
            other = self.make_capture("1002")
            self.assertTrue(worker.run_more_once(0.1))
            self.assertEqual(fetch.call_count, 1)  # waits, and is still planned
            worker.run_pull_once()
            other.refresh_from_db()
            self.assertEqual(other.state, "ocr_queued")
            self.assertTrue(worker.run_more_once(0.1))
            self.assertEqual(fetch.call_count, 3)

    def test_a_photo_that_arrives_while_another_is_read_is_read_too(self):
        plates = iter(
            [ocr_reading(GOOD, second="59T1-608.17")] + [ocr_reading(GOOD)] * 2
        )
        shots = iter(jpeg_bytes((50 * n, 0, 0)) for n in range(1, 4))

        def read(source):
            worker.run_more_once(0.1)  # another thread, meanwhile
            return next(plates)

        with patch(
            "platecam.worker.fetch_snapshot", side_effect=lambda *a, **k: next(shots)
        ), patch("platecam.worker.recognize_image", side_effect=read):
            worker.run_pull_once()
            worker.run_ocr_once()
        self.assertEqual(self.result(), ("saved", GOOD, "accepted", 2))

    def test_a_restart_uses_the_photos_there_are(self):
        with self.snapshot_ok(), self.ocr_ok():
            worker.run_pull_once()
            worker.run_ocr_once()
        self.assertEqual(self.result()[0], "more")
        worker.more.clear()  # the worker was stopped
        worker.recover_stale()
        self.assertEqual(self.result()[0], "more")
        PlateCapture.objects.filter(pk=self.capture.pk).update(
            pulled_at=timezone.now() - timedelta(seconds=30)
        )
        with self.ocr_ok() as read:
            worker.run_until_idle()
        read.assert_not_called()  # read before the restart
        self.assertEqual(self.result()[2], "accepted")


class PersonFirstTests(PhotosBase):
    def test_a_correction_while_reading_wins(self):
        def read(source):
            settle(self.capture, "30A-1", None)
            return ocr_reading(GOOD)

        with self.snapshot_ok(), patch(
            "platecam.worker.recognize_image", side_effect=read
        ):
            worker.run_until_idle(limit=20)
        self.assertEqual(self.result(), ("saved", "30A-1", "settled", 1))
        self.assertEqual(len(self.files()), 1)


class ListTests(SimpleTestCase):
    def job(self, due, capture=1):
        return worker._MorePhoto(time.monotonic() + due, capture, 2, 3, b"")

    def test_soonest_first_and_only_when_due(self):
        jobs = worker._MoreList()
        jobs.add(self.job(5, 1))
        self.assertIsNone(jobs.take(0.01))
        jobs.add(self.job(0.03, 2))
        self.assertEqual(jobs.take(1).capture, 2)
        self.assertEqual(len(jobs), 1)
