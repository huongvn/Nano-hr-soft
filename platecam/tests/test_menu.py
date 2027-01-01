"""Menu, optional-app registration and worker command when disabled (T013)."""

from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from horilla.settings.base import _check_disabled_apps
from platecam import sidebar

from .fixtures import make_company, make_role_user, temp_media


class MenuConfigTests(SimpleTestCase):
    def test_platecam_is_optional_and_in_the_sidebar(self):
        self.assertIn("platecam", settings.OPTIONAL_APPS)
        self.assertIn("platecam", settings.INSTALLED_APPS)
        self.assertIn("platecam", settings.SIDEBARS)
        _check_disabled_apps(["platecam"])

    def test_sidebar_definition(self):
        self.assertEqual(str(sidebar.MENU), "Vehicles")
        submenus = [str(item["menu"]) for item in sidebar.SUBMENUS]
        self.assertEqual(
            submenus, ["Captures", "Accuracy", "Cameras", "Vehicle registry"]
        )


class SidebarRenderTests(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Menu Plate Ltd")
        self.manager = make_role_user(
            "menumgr",
            self.company,
            ("attendance", "view_attendance"),
            ("biometric", "manage_access_control"),
        )
        self.nobody = make_role_user("menunobody", self.company)

    def test_vehicles_menu_renders_for_the_manager_only(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("platecam-captures"))
        self.assertContains(response, "Vehicles")
        self.assertContains(response, reverse("platecam-cameras"))
        self.client.force_login(self.nobody)
        response = self.client.get("/dashboard/", follow=True)
        self.assertNotContains(response, "Vehicle registry")


class WorkerCommandTests(SimpleTestCase):
    def test_disabled_module_idles_instead_of_failing(self):
        out = StringIO()
        with patch("django.apps.apps.is_installed", return_value=False):
            call_command("platecam_worker", "--once", stdout=out)
        self.assertIn("platecam is disabled", out.getvalue())
