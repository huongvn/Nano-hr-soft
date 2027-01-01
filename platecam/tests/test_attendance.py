"""Plate captures on the attendance detail (T017)."""

from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from attendance.models import AttendanceActivity
from biometric.attendance_ext import AttendanceDetailWithSnapshots
from horilla.testkit.factories import make_company, make_employee
from platecam import worker
from platecam.attendance_ext import captures_for, plate_captures_html
from platecam.models import PlateCapture

from .fixtures import (
    jpeg_bytes,
    make_camera,
    make_log,
    make_pairing,
    make_terminal,
    ocr_reading,
    temp_media,
)


class AttendanceExtTests(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Att Plate Ltd")
        self.terminal = make_terminal("ATT-FID", company=self.company)
        self.camera = make_camera("Gate", self.company)
        make_pairing(self.camera, self.terminal, "recognition")
        self.employee = make_employee(company=self.company, email="a@attplate.test")
        now = timezone.now()
        self.now = now
        make_log(self.terminal, when=now, employee=self.employee)
        with patch("platecam.worker.fetch_snapshot", return_value=jpeg_bytes()), patch(
            "platecam.worker.recognize_image",
            return_value=ocr_reading("30A-123.45", 0.92, box=(0, 0, 40, 20)),
        ):
            worker.run_until_idle()
        self.capture = PlateCapture.objects.get()
        self.activity = SimpleNamespace(
            employee_id=self.employee.pk,
            in_datetime=now,
            out_datetime=None,
        )

    def test_captures_for_a_window(self):
        self.assertEqual(captures_for(self.activity), [self.capture])
        empty = SimpleNamespace(
            employee_id=self.employee.pk,
            in_datetime=self.now - timezone.timedelta(hours=2),
            out_datetime=None,
        )
        self.assertEqual(captures_for(empty), [])

    def test_html_shows_the_thumbnail_and_plate(self):
        html = plate_captures_html(self.activity)
        self.assertIn(self.capture.image.url, html)
        self.assertIn("30A-123.45", html)
        self.assertIn(reverse("platecam-capture", args=[self.capture.pk]), html)
        self.assertEqual(
            plate_captures_html(
                SimpleNamespace(
                    employee_id=self.employee.pk, in_datetime=None, out_datetime=None
                )
            ),
            "",
        )

    def test_a_plate_that_needs_checking_says_so(self):
        self.assertNotIn("Needs checking", plate_captures_html(self.activity))
        PlateCapture.objects.filter(pk=self.capture.pk).update(review="check")
        self.assertIn("Needs checking", plate_captures_html(self.activity))

    def test_method_is_injected_and_body_has_the_row(self):
        html = AttendanceActivity.plate_captures_html(self.activity)
        self.assertIn(self.capture.image.url, html)
        view = AttendanceDetailWithSnapshots()
        labels = [str(row[0]) for row in view.body]
        self.assertIn("Recognition snapshot", labels)
        self.assertIn("Plate camera", labels)

    def test_row_is_omitted_when_the_app_is_disabled(self):
        with patch("django.apps.apps.is_installed", return_value=False):
            view = AttendanceDetailWithSnapshots()
            labels = [str(row[0]) for row in view.body]
            self.assertNotIn("Plate camera", labels)
            self.assertEqual(AttendanceActivity.plate_captures_html(self.activity), "")
