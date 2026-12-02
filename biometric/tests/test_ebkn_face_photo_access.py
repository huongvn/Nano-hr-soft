"""Who may see and change attendance face photos (specs/002-ebkn-faceid, T025)."""

import shutil
import tempfile
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from biometric.models import BiometricEmployees, EbknUserSync, EmployeeFacePhoto
from employee.models import EmployeeWorkInformation
from horilla.testkit.factories import make_company, make_employee, make_user

from .ebkn_fixtures import make_terminal
from .test_ebkn_faces import noisy

MEDIA = tempfile.mkdtemp(prefix="fhui-ebkn-media-")
HX = {"HTTP_HX_REQUEST": "true"}


def upload(name="face.png", size=(600, 800)):
    return SimpleUploadedFile(name, noisy(*size), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA)
class FacePhotoAccessTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        company = make_company("Face Ltd")
        cls.hr = make_user("facehr")
        make_employee(company=company, email="hr@face.test", user=cls.hr)
        cls.hr.user_permissions.add(
            Permission.objects.get(codename="manage_face_enrolment")
        )
        cls.manager_user = make_user("facemanager")
        cls.manager = make_employee(
            company=company, email="mgr@face.test", user=cls.manager_user
        )
        cls.manager_user.user_permissions.add(
            Permission.objects.get(codename="view_employee")
        )
        cls.subject_user = make_user("facesubject")
        cls.subject = make_employee(
            company=company, email="sub@face.test", user=cls.subject_user
        )
        EmployeeWorkInformation.objects.filter(employee_id=cls.subject).update(
            reporting_manager_id=cls.manager
        )
        cls.colleague = make_user("facecolleague")
        make_employee(company=company, email="col@face.test", user=cls.colleague)

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.photo = EmployeeFacePhoto.objects.create(
            employee=self.subject, photo=upload()
        )

    def media(self, user):
        self.client.force_login(user)
        return self.client.get("/media/" + self.photo.photo.name)

    def test_file_is_served_to_the_employee_and_permission_holders(self):
        self.assertEqual(self.media(self.subject_user).status_code, 200)
        self.assertEqual(self.media(self.hr).status_code, 200)

    def test_file_is_refused_to_colleague_and_reporting_manager(self):
        self.assertEqual(self.media(self.colleague).status_code, 404)
        self.assertEqual(self.media(self.manager_user).status_code, 404)

    def section(self, user, **post):
        self.client.force_login(user)
        url = reverse("ebkn-face-photo", args=[self.subject.pk])
        if post:
            return self.client.post(url, post, **HX)
        return self.client.get(url, **HX)

    def test_section_visible_to_self_and_hr_only(self):
        self.assertEqual(self.section(self.subject_user).status_code, 200)
        self.assertNotContains(self.section(self.subject_user), 'type="file"')
        self.assertContains(self.section(self.hr), 'type="file"')
        self.assertEqual(self.section(self.colleague).status_code, 403)
        self.assertEqual(self.section(self.manager_user).status_code, 403)

    def test_only_permission_holders_change_it(self):
        old_name = self.photo.photo.name
        response = self.section(self.subject_user, photo=upload("new.png"))
        self.assertEqual(response.status_code, 403)
        self.section(self.hr, photo=upload("new.png", (640, 820)))
        self.photo.refresh_from_db()
        self.assertNotEqual(self.photo.photo.name, old_name)
        self.assertEqual(self.photo.updated_by, self.hr)

    def test_unusable_image_is_refused_with_its_reason(self):
        response = self.section(self.hr, photo=upload("tiny.png", (30, 30)))
        self.assertContains(response, "too small")

    def test_remove(self):
        self.section(self.hr, action="remove")
        self.assertFalse(EmployeeFacePhoto.objects.exists())

    def test_saving_a_photo_queues_every_ebkn_terminal_of_the_employee(self):
        gate_a = make_terminal("GATE-A")
        gate_b = make_terminal("GATE-B")
        for terminal, user_id in ((gate_a, "7"), (gate_b, "8")):
            BiometricEmployees.objects.create(
                device_id=terminal.device, user_id=user_id, employee_id=self.subject
            )
        EbknUserSync.objects.update(with_photo=False)
        self.section(self.hr, photo=upload("again.png", (650, 830)))
        self.assertEqual(
            sorted(
                EbknUserSync.objects.filter(with_photo=True).values_list(
                    "terminal__serial_no", "user_id"
                )
            ),
            [("GATE-A", "7"), ("GATE-B", "8")],
        )
