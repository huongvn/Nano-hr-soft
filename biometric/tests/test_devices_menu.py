"""
The Devices menu (specs/005-cgw-lift-gateway, owner update 2026-12-07, T051):
Biometric Devices and Gateways sit together in a top-level menu after Attendance.
"""

from django.test import RequestFactory, TestCase

from horilla.config import get_MENUS

from .access_fixtures import AccessWorld


class DevicesMenuTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("dm")

    def menus(self, user):
        self.client.force_login(user)
        request = RequestFactory().get("/")
        request.user = user
        request.session = self.client.session
        return {
            str(menu["menu"]): [str(sub["menu"]) for sub in menu["submenu"]]
            for menu in get_MENUS(request)["sidebar"]
        }, [str(menu["menu"]) for menu in get_MENUS(request)["sidebar"]]

    def test_devices_menu_follows_attendance_with_both_device_pages(self):
        menus, order = self.menus(self.w.manager)
        self.assertEqual(menus["Devices"], ["Biometric Devices", "Gateways"])
        self.assertEqual(order.index("Devices"), order.index("Attendance") + 1)

    def test_attendance_and_access_control_no_longer_list_devices(self):
        menus, _order = self.menus(self.w.manager)
        self.assertNotIn("Biometric Devices", menus["Attendance"])
        self.assertEqual(
            menus["Access Control"], ["Schedules", "Access levels", "Validity dates"]
        )

    def test_a_viewer_sees_devices_and_nobody_does_not(self):
        menus, _order = self.menus(self.w.viewer)
        self.assertIn("Devices", menus)
        menus, _order = self.menus(self.w.nobody)
        self.assertNotIn("Devices", menus)
