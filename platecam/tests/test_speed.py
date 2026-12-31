"""Lowest delay and no wrong vehicle (Phase 11: T049–T053)."""

import sys
import threading
import time
from datetime import timedelta
from unittest.mock import MagicMock, patch

import numpy as np
import requests
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from biometric.models import EbknTerminal
from platecam import snapshots, streams, wake, worker
from platecam.models import PlateCapture
from platecam.snapshots import SnapshotError, fetch_snapshot

from .fixtures import jpeg_bytes, make_camera, make_log, make_pairing, make_vehicle
from .test_snapshots import CAPABILITIES, PROFILES, SNAPSHOT_URI, FakeCamera
from .test_views import ViewBase
from .test_worker import WorkerBase


class SignalTests(SimpleTestCase):
    def test_a_wake_up_before_the_wait_is_not_lost(self):
        signal = wake.Signal()
        seen = signal.count
        signal.set()
        started = time.monotonic()
        signal.wait(seen, 5)
        self.assertLess(time.monotonic() - started, 1)

    def test_waits_no_longer_than_the_interval(self):
        signal = wake.Signal()
        started = time.monotonic()
        signal.wait(signal.count, 0.05)
        self.assertLess(time.monotonic() - started, 2)


class NotifyTests(TestCase):
    """
    Real NOTIFY between two connections, as between gateway and worker.

    Both ends run in threads with a connection of their own, outside the test's
    transaction. A TransactionTestCase would empty every table afterwards, including
    the rows seeded by migrations that other suites rely on.
    """

    @staticmethod
    def notify():
        try:
            wake.notify()
        finally:
            connection.close()

    def test_listener_wakes_on_commit(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL only")
        signal, stop, ready = wake.Signal(), threading.Event(), threading.Event()
        thread = threading.Thread(
            target=wake.listen, args=(signal, stop, ready), daemon=True
        )
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop.set)
        self.assertTrue(ready.wait(5))
        seen = signal.count
        sender = threading.Thread(target=self.notify)
        sender.start()
        sender.join(5)
        deadline = time.monotonic() + 3
        while signal.count == seen and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertGreater(signal.count, seen)


class DelayTests(WorkerBase):
    def age(self, capture, seconds):
        PlateCapture.objects.filter(pk=capture.pk).update(
            created_at=timezone.now() - timedelta(seconds=seconds)
        )

    def test_queueing_notifies_the_worker(self):
        with patch("platecam.signals.notify") as notify:
            self.make_capture()
        notify.assert_called_once_with()

    def test_photo_past_the_maximum_delay_is_skipped(self):
        late, fresh = self.make_capture("1"), self.make_capture("2")
        self.age(late, 4)
        with self.snapshot_ok() as fetch:
            while worker.run_pull_once():
                pass
        self.assertEqual(fetch.call_count, 1)
        late.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual((late.state, fresh.state), ("skipped", "ocr_queued"))
        self.assertIn("another vehicle", late.last_error)
        self.assertIsNotNone(late.finished_at)

    def test_no_retry_after_the_delay_and_the_reason_stays(self):
        capture = self.make_capture()

        def slow(camera):
            self.age(capture, 6)
            raise SnapshotError("The camera did not answer in time.")

        with patch("platecam.worker.fetch_snapshot", side_effect=slow):
            worker.run_pull_once()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "failed")
        self.assertIn("did not answer in time", capture.last_error)

    def clock(self, seconds):
        now = timezone.now()
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(
            device_clock=now + timedelta(seconds=seconds), clock_checked_at=now
        )
        self.terminal.refresh_from_db()

    def queue(self, age, user_id="1"):
        make_log(
            self.terminal,
            user_id=user_id,
            when=timezone.now() - timedelta(seconds=age),
        )
        return PlateCapture.objects.order_by("pk").last().state

    def test_event_age_allows_for_the_terminal_clock(self):
        self.clock(0)
        self.assertEqual(self.queue(1, "1"), "queued")
        self.assertEqual(self.queue(40, "2"), "skipped")  # re-sent after an outage
        self.clock(-300)  # five minutes slow
        self.assertEqual(self.queue(300, "3"), "queued")
        self.assertEqual(self.queue(360, "4"), "skipped")
        self.clock(300)
        self.assertEqual(self.queue(-300, "5"), "queued")

    def test_a_clock_just_corrected_does_not_skip(self):
        self.clock(-300)  # last known error, but the terminal has been set since
        self.assertEqual(self.queue(1), "queued")

    def test_unknown_clock_keeps_the_wide_window(self):
        self.assertEqual(self.queue(40), "queued")

    def test_two_photos_at_a_time_per_camera(self):
        other = make_camera("Other", self.company)
        for number in range(3):
            self.make_capture(str(number))
        make_pairing(other, self.terminal)
        self.make_capture("9")
        claimed = []

        def fetch(camera):
            claimed.append(camera.pk)
            if len(claimed) < 4:
                worker.run_pull_once()  # another thread, while this one waits
            return jpeg_bytes()

        with patch("platecam.worker.fetch_snapshot", side_effect=fetch):
            worker.run_pull_once()
        self.assertEqual(claimed[:3], [self.camera.pk, self.camera.pk, other.pk])


class KeptHttpTests(SimpleTestCase):
    def setUp(self):
        snapshots.forget_clients()
        self.addCleanup(snapshots.forget_clients)

    def answers(self, *items):
        return patch("platecam.snapshots.requests.Session.request", side_effect=items)

    def response(self, status=200, content=None):
        answer = MagicMock(status_code=status)
        answer.content = jpeg_bytes() if content is None else content
        return answer

    def test_session_and_thread_are_kept(self):
        used = []

        def request(session, *args, **kwargs):
            used.append((id(session), threading.get_ident()))
            return self.response()

        with patch("platecam.snapshots.requests.Session.request", request):
            for _ in range(3):
                fetch_snapshot(FakeCamera())
        self.assertEqual(len(set(used)), 1)

    def test_basic_is_remembered(self):
        camera = FakeCamera()
        with self.answers(self.response(401), self.response(), self.response()) as get:
            fetch_snapshot(camera)
            fetch_snapshot(camera)
        self.assertEqual(get.call_count, 3)

    def test_closed_kept_connection_is_retried_once(self):
        closed = requests.ConnectionError("closed")
        with self.answers(self.response(), closed, self.response()):
            fetch_snapshot(FakeCamera())
            fetch_snapshot(FakeCamera())
        with self.answers(closed, closed):
            with self.assertRaises(SnapshotError):
                fetch_snapshot(FakeCamera())

    def test_onvif_address_is_kept_and_asked_again_when_it_fails(self):
        camera = FakeCamera(mode="onvif", address="http://cam/onvif/device_service")
        soap = [
            self.response(content=c) for c in (CAPABILITIES, PROFILES, SNAPSHOT_URI)
        ]
        photo, gone = self.response(), self.response(404)
        with self.answers(*soap, photo, photo, gone, *soap, photo) as calls:
            for _ in range(3):
                fetch_snapshot(camera)
        self.assertEqual(calls.call_count, 10)


class FakeVideo:
    """cv2.VideoCapture whose frames carry their number."""

    opened = 0

    def __init__(self, *args):
        type(self).opened += 1
        self.number = 0

    def isOpened(self):
        return True

    def grab(self):
        time.sleep(0.01)
        self.number += 1
        return True

    def retrieve(self):
        return True, np.full((8, 8, 3), self.number % 250, dtype=np.uint8)

    def release(self):
        pass


class StreamTests(SimpleTestCase):
    def setUp(self):
        FakeVideo.opened = 0
        self.addCleanup(streams.stop_all)
        cv2 = MagicMock()
        cv2.VideoCapture = FakeVideo
        cv2.imencode.side_effect = lambda ext, frame, options: (
            True,
            np.frombuffer(jpeg_bytes(), dtype=np.uint8),
        )
        patcher = patch.dict(sys.modules, {"cv2": cv2})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_one_open_stream_serves_every_photo(self):
        camera = FakeCamera(mode="rtsp", address="rtsp://cam/live")
        streams.keep([camera])
        self.assertTrue(streams.wait_ready(camera, 5))
        for _ in range(3):
            self.assertTrue(fetch_snapshot(camera).startswith(b"\xff\xd8"))
        self.assertEqual(FakeVideo.opened, 1)

    def test_without_a_kept_stream_it_opens_one_for_the_photo(self):
        with patch.object(FakeVideo, "read", create=True) as read:
            read.return_value = (True, np.zeros((8, 8, 3), dtype=np.uint8))
            fetch_snapshot(FakeCamera(mode="rtsp", address="rtsp://cam/live"))
        self.assertEqual(FakeVideo.opened, 1)

    def test_streams_follow_the_camera_list(self):
        one = FakeCamera(mode="rtsp", address="rtsp://cam/1")
        two = FakeCamera(mode="rtsp", address="rtsp://cam/2")
        streams.keep([one])
        streams.keep([two])
        self.assertTrue(streams.wait_ready(two, 5))
        self.assertFalse(streams.wait_ready(one, 0))


class StreamListTests(WorkerBase):
    def test_only_paired_enabled_rtsp_cameras_are_kept_open(self):
        paired = make_camera("A", self.company, mode="rtsp", address="rtsp://a")
        make_pairing(paired, self.terminal)
        make_camera("B", self.company, mode="rtsp", address="rtsp://b")
        off = make_camera(
            "C", self.company, mode="rtsp", address="rtsp://c", enabled=False
        )
        make_pairing(off, self.terminal)
        self.assertEqual([c.pk for c in worker.streamed_cameras()], [paired.pk])


class OtherOwnerTests(ViewBase):
    def test_another_persons_vehicle_is_marked_and_filtered(self):
        from horilla.testkit.factories import make_employee

        friend = make_employee(
            company=self.company, email="minh@views.test", first_name="Minh"
        )
        theirs = make_vehicle(self.company, "51C-1", friend)
        mine = make_vehicle(self.company, "30A-1", self.employee)
        other = self.capture("1", state="saved", plate="51C-1", plate_key="51C1")
        PlateCapture.objects.filter(pk=other.pk).update(vehicle=theirs)
        own = self.capture("2", state="saved", plate="30A-1", plate_key="30A1")
        PlateCapture.objects.filter(pk=own.pk).update(vehicle=mine)
        self.client.force_login(self.viewer)
        text = "Another person's vehicle"
        for capture, marked in ((other, True), (own, False)):
            capture.refresh_from_db()
            self.assertEqual(capture.is_other_owner, marked)
            page = self.client.get(reverse("platecam-capture", args=[capture.pk]))
            (self.assertContains if marked else self.assertNotContains)(
                page, text, html=False
            )
        page = self.client.get(reverse("platecam-captures"), {"match": "other"})
        self.assertEqual([e.pk for e in page.context["page"].object_list], [other.pk])
