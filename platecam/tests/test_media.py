"""Protected media rule for plate captures and crops (T015)."""

from unittest.mock import patch

from django.test import TestCase

from employee.models import EmployeeWorkInformation
from horilla.testkit.factories import make_company, make_employee, make_user
from platecam import worker
from platecam.ocr import OcrReading

from .fixtures import (
    jpeg_bytes,
    make_camera,
    make_log,
    make_pairing,
    make_role_user,
    make_terminal,
    temp_media,
)


class MediaAccessTests(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Media Plate Ltd")
        self.terminal = make_terminal("MED-FID", company=self.company)
        self.camera = make_camera("Gate", self.company)
        make_pairing(self.camera, self.terminal, "recognition")
        self.subject_user = make_user("medsubject")
        self.subject = make_employee(
            company=self.company, email="s@med.test", user=self.subject_user
        )
        self.manager_emp_user = make_user("medrep")
        self.reporting_manager = make_employee(
            company=self.company, email="r@med.test", user=self.manager_emp_user
        )
        EmployeeWorkInformation.objects.filter(employee_id=self.subject).update(
            reporting_manager_id=self.reporting_manager
        )
        self.colleague = make_user("medcolleague")
        make_employee(company=self.company, email="c@med.test", user=self.colleague)
        self.log_viewer = make_role_user(
            "medlog", self.company, ("biometric", "view_ebknlog")
        )
        self.attendance_user = make_role_user(
            "medatt", self.company, ("attendance", "view_attendance")
        )
        self.manage_user = make_role_user(
            "medmgr", self.company, ("biometric", "manage_access_control")
        )
        make_log(self.terminal, employee=self.subject)
        with patch("platecam.worker.fetch_snapshot", return_value=jpeg_bytes()), patch(
            "platecam.worker.recognize_image",
            return_value=OcrReading("30A-123.45", 0.9, box=(0, 0, 40, 20)),
        ):
            worker.run_until_idle()
        from platecam.models import PlateCapture

        self.capture = PlateCapture.objects.get()
        self.assertTrue(self.capture.image and self.capture.crop)

    def media(self, user, field="image"):
        self.client.force_login(user)
        return self.client.get("/media/" + getattr(self.capture, field).name)

    def test_image_and_crop_visibility(self):
        for field in ("image", "crop"):
            with self.subTest(field=field):
                self.assertEqual(self.media(self.subject_user, field).status_code, 200)
                self.assertEqual(
                    self.media(self.manager_emp_user, field).status_code, 200
                )
                self.assertEqual(
                    self.media(self.attendance_user, field).status_code, 200
                )
                self.assertEqual(self.media(self.manage_user, field).status_code, 200)
                self.assertEqual(self.media(self.colleague, field).status_code, 404)
                self.assertEqual(self.media(self.log_viewer, field).status_code, 404)
