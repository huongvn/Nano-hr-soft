"""Employees on an EBKN terminal and user import (specs/002-ebkn-faceid, T031/T032)."""

from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from base.models import BiometricAttendance, Department
from biometric.ebkn_views import propose_user_id
from biometric.models import BiometricEmployees, EbknCommand, EbknUserSync
from employee.models import EmployeeWorkInformation
from horilla.testkit.factories import make_company, make_employee, make_user

from .ebkn_fixtures import make_terminal


class ProposeUserIdTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = make_company("Propose Ltd")

    def employee(self, badge):
        employee = make_employee(company=self.company, email=f"{badge or 'x'}@p.test")
        employee.badge_id = badge
        return employee

    def test_numeric_badge_is_used_when_free(self):
        self.assertEqual(propose_user_id(self.employee("1205"), set()), "1205")

    def test_otherwise_next_free_number(self):
        self.assertEqual(propose_user_id(self.employee("NV-07"), {"3", "9", "A"}), "10")
        self.assertEqual(propose_user_id(self.employee("1205"), {"1205"}), "1206")
        self.assertEqual(propose_user_id(self.employee(""), set()), "1")
        self.assertEqual(propose_user_id(self.employee("123456789"), set()), "1")


class TerminalEmployeesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = make_company("Team Ltd")
        for company in (None, cls.company):
            BiometricAttendance.objects.update_or_create(
                company_id=company, defaults={"is_installed": True}
            )
        cls.admin = make_user("teamadmin", is_superuser=True)
        make_employee(company=cls.company, email="admin@team.test", user=cls.admin)
        cls.sales = Department.objects.create(department="Sales")
        cls.sales.company_id.add(cls.company)
        cls.a = make_employee(company=cls.company, email="a@team.test", first_name="A")
        cls.b = make_employee(company=cls.company, email="b@team.test", first_name="B")
        for employee, badge in ((cls.a, "501"), (cls.b, "S-2")):
            employee.badge_id = badge
            employee.save()
            EmployeeWorkInformation.objects.filter(employee_id=employee).update(
                department_id=cls.sales
            )

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.terminal = make_terminal("TEAM-1", state="approved")
        self.device = self.terminal.device
        self.client.force_login(self.admin)

    def test_generic_employee_link_opens_the_ebkn_screen(self):
        response = self.client.get(
            reverse("biometric-device-employees", args=[self.device.pk])
        )
        self.assertRedirects(
            response,
            reverse("ebkn-terminal-employees", args=[self.device.pk]),
            fetch_redirect_response=False,
        )

    def test_assign_a_department_with_proposed_ids(self):
        self.client.post(
            reverse("ebkn-assign", args=[self.device.pk]),
            {"department_id": self.sales.pk},
        )
        mapped = dict(
            BiometricEmployees.objects.filter(device_id=self.device).values_list(
                "employee_id", "user_id"
            )
        )
        self.assertEqual(mapped[self.a.pk], "501")
        self.assertEqual(mapped[self.b.pk], "502")
        self.assertEqual(
            sorted(EbknUserSync.objects.values_list("user_id", flat=True)),
            ["501", "502"],
        )
        page = self.client.get(
            reverse("ebkn-terminal-employees", args=[self.device.pk])
        )
        self.assertContains(page, "501")
        self.assertContains(page, "Waiting")

    def test_assigning_twice_does_not_duplicate(self):
        url = reverse("ebkn-assign", args=[self.device.pk])
        self.client.post(url, {"employee_ids": [self.a.pk]})
        self.client.post(url, {"employee_ids": [self.a.pk]})
        self.assertEqual(
            BiometricEmployees.objects.filter(device_id=self.device).count(), 1
        )

    def test_resend_and_unassign(self):
        mapping = BiometricEmployees.objects.create(
            device_id=self.device, user_id="501", employee_id=self.a
        )
        EbknUserSync.objects.all().delete()
        self.client.post(reverse("ebkn-resend", args=[self.device.pk, mapping.pk]))
        self.assertTrue(
            EbknUserSync.objects.filter(user_id="501", with_photo=True).exists()
        )
        EbknUserSync.objects.all().delete()
        self.client.post(reverse("ebkn-unassign", args=[self.device.pk, mapping.pk]))
        self.assertFalse(BiometricEmployees.objects.exists())
        self.assertTrue(EbknUserSync.objects.filter(user_id="501").exists())

    def test_import_review_links_only_confirmed_rows(self):
        BiometricEmployees.objects.create(
            device_id=self.device, user_id="9", employee_id=self.b
        )
        command = EbknCommand.objects.create(
            terminal=self.terminal,
            kind=EbknCommand.IMPORT_USERS,
            status="done",
            result={
                "users": [
                    {
                        "user_id": "501",
                        "name": "A on terminal",
                        "enabled": True,
                        "face": True,
                    },
                    {
                        "user_id": "777",
                        "name": "Stranger",
                        "enabled": True,
                        "face": False,
                    },
                    {"user_id": "9", "name": "B", "enabled": True, "face": True},
                ]
            },
        )
        url = reverse("ebkn-import-review", args=[command.pk])
        page = self.client.get(url)
        self.assertContains(page, "suggested by badge ID")
        self.assertContains(page, "Already linked to")
        self.assertFalse(BiometricEmployees.objects.filter(user_id="501").exists())

        self.client.post(
            url,
            {
                "confirm": ["501"],
                "employee_501": self.a.pk,
                "employee_777": self.a.pk,  # not ticked: ignored
            },
        )
        self.assertEqual(
            sorted(
                BiometricEmployees.objects.filter(device_id=self.device).values_list(
                    "user_id", flat=True
                )
            ),
            ["501", "9"],
        )
