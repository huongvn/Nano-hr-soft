"""Capture triggers: event kinds, windows, late events, duplicates (T003)."""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from biometric.models import BiometricEmployees, EbknLog
from horilla.testkit.factories import make_company, make_employee
from platecam import plates
from platecam.models import PlateCapture
from platecam.plates import clean_plate, normalise_plate
from platecam.signals import queue_captures

from .fixtures import (
    local_time,
    make_camera,
    make_log,
    make_pairing,
    make_terminal,
    temp_media,
)


class PlateTextTests(TestCase):
    def test_clean_and_normalise(self):
        self.assertEqual(clean_plate("  30a-123.45 "), "30A-123.45")
        self.assertEqual(normalise_plate("30a-123.45"), "30A12345")
        self.assertEqual(normalise_plate("30A 12345"), "30A12345")
        self.assertEqual(clean_plate("!!!"), "")
        self.assertEqual(normalise_plate(None), "")

    def test_pairing_kinds(self):
        from types import SimpleNamespace

        def pairing(kind):
            return SimpleNamespace(event_kind=kind)

        self.assertTrue(plates.pairing_matches(pairing("any"), "refused"))
        self.assertTrue(plates.pairing_matches(pairing("recognition"), "departure"))
        self.assertFalse(plates.pairing_matches(pairing("recognition"), "refused"))
        self.assertTrue(plates.pairing_matches(pairing("arrival"), "arrival"))
        self.assertFalse(plates.pairing_matches(pairing("arrival"), "departure"))
        self.assertTrue(plates.pairing_matches(pairing("departure"), "departure"))
        self.assertTrue(plates.pairing_matches(pairing("refused"), "refused"))


class CaptureTriggerTests(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Trigger Ltd")
        self.terminal = make_terminal("FID-100", company=self.company)
        self.camera = make_camera("Gate", self.company)

    def test_arrival_creates_a_queued_capture(self):
        make_pairing(self.camera, self.terminal, "arrival")
        when = timezone.now()
        log = make_log(self.terminal, when=when, attend_stat="Duty On")
        capture = PlateCapture.objects.get()
        self.assertEqual(
            (
                capture.camera_id,
                capture.camera_name,
                capture.company_id_id,
                capture.log_id,
                capture.terminal_id,
                capture.terminal_serial,
                capture.event_kind,
                capture.state,
            ),
            (
                self.camera.pk,
                "Gate",
                self.company.pk,
                log.pk,
                self.terminal.pk,
                "FID-100",
                "arrival",
                "queued",
            ),
        )
        self.assertEqual(capture.event_at, when)

    def test_event_kind_matching(self):
        camera2 = make_camera("Gate 2", self.company)
        make_pairing(self.camera, self.terminal, "departure")
        make_log(self.terminal, user_id="1", attend_stat="Duty On")
        self.assertFalse(PlateCapture.objects.exists())

        make_pairing(camera2, self.terminal, "recognition")
        make_log(self.terminal, user_id="2", attend_stat="Duty Off")
        self.assertEqual(
            set(PlateCapture.objects.values_list("camera_name", "event_kind")),
            {("Gate 2", "departure"), ("Gate", "departure")},
        )

        refused_camera = make_camera("Refused cam", self.company)
        make_pairing(refused_camera, self.terminal, "refused")
        make_log(self.terminal, user_id="3", action="VerifyFail", attend_stat="Duty On")
        self.assertEqual(PlateCapture.objects.filter(event_kind="refused").count(), 1)
        self.assertEqual(PlateCapture.objects.filter(camera=refused_camera).count(), 1)

        any_camera = make_camera("Any cam", self.company)
        make_pairing(any_camera, self.terminal, "any")
        make_log(self.terminal, user_id="4", attend_stat="Duty On")
        self.assertEqual(PlateCapture.objects.filter(camera=any_camera).count(), 1)

    def test_active_window_and_overnight_window(self):
        make_pairing(
            self.camera,
            self.terminal,
            "any",
            window_start=local_time(8).time(),
            window_end=local_time(17).time(),
        )
        make_log(self.terminal, user_id="1", when=local_time(10))
        self.assertEqual(PlateCapture.objects.count(), 1)
        make_log(self.terminal, user_id="2", when=local_time(18))
        self.assertEqual(PlateCapture.objects.count(), 1)

        camera2 = make_camera("Night cam", self.company)
        make_pairing(
            camera2,
            self.terminal,
            "any",
            window_start=local_time(22).time(),
            window_end=local_time(6).time(),
        )
        make_log(self.terminal, user_id="3", when=local_time(23))
        make_log(self.terminal, user_id="4", when=local_time(3))
        make_log(self.terminal, user_id="5", when=local_time(12))
        self.assertEqual(PlateCapture.objects.filter(camera=camera2).count(), 2)

    def test_late_event_is_skipped_with_reason(self):
        make_pairing(self.camera, self.terminal, "recognition")
        old = timezone.now() - timedelta(minutes=10)
        make_log(self.terminal, when=old)
        capture = PlateCapture.objects.get()
        self.assertEqual(capture.state, "skipped")
        self.assertEqual(
            capture.last_error, "The event is older than the capture window."
        )
        self.assertIsNotNone(capture.finished_at)

    def test_disabled_camera_or_pairing_captures_nothing(self):
        pairing = make_pairing(self.camera, self.terminal, "recognition")
        pairing.enabled = False
        pairing.save()
        make_log(self.terminal)
        self.assertFalse(PlateCapture.objects.exists())
        pairing.enabled = True
        pairing.save()
        self.camera.enabled = False
        self.camera.save()
        make_log(self.terminal, user_id="2")
        self.assertFalse(PlateCapture.objects.exists())

    def test_no_pairing_no_capture(self):
        make_log(self.terminal)
        self.assertFalse(PlateCapture.objects.exists())

    def test_duplicate_delivery_creates_one_capture(self):
        make_pairing(self.camera, self.terminal, "recognition")
        log = make_log(self.terminal)
        queue_captures(log)
        self.assertEqual(PlateCapture.objects.count(), 1)

    def test_many_to_many_pairings(self):
        camera2 = make_camera("Second cam", self.company)
        other_terminal = make_terminal("FID-200", company=self.company)
        make_pairing(self.camera, self.terminal, "arrival")
        make_pairing(camera2, self.terminal, "arrival")
        make_pairing(self.camera, other_terminal, "recognition")
        make_log(self.terminal, user_id="1")
        self.assertEqual(PlateCapture.objects.count(), 2)
        make_log(other_terminal, user_id="2")
        self.assertEqual(PlateCapture.objects.count(), 3)
        self.assertEqual(
            PlateCapture.objects.filter(terminal=other_terminal).count(), 1
        )

    def test_employee_mapping_updates_capture(self):
        make_pairing(self.camera, self.terminal, "recognition")
        log = make_log(self.terminal, user_id="77")
        capture = PlateCapture.objects.get()
        self.assertIsNone(capture.employee_id)
        employee = make_employee(company=self.company, email="mapped@trigger.test")
        BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="77", employee_id=employee
        )
        capture.refresh_from_db()
        self.assertEqual(capture.employee_id, employee.pk)
        self.assertIsNone(log.employee_id)

    def test_signal_failure_never_breaks_log_save(self):
        with patch("platecam.signals.queue_captures", side_effect=RuntimeError("boom")):
            with self.assertLogs("platecam.signals", "ERROR"):
                log = make_log(self.terminal)
        self.assertTrue(EbknLog.objects.filter(pk=log.pk).exists())
