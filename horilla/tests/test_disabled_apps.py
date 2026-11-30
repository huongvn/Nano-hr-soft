"""HORILLA_DISABLED_APPS: which optional apps may be switched off, and with what."""

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from horilla.settings.base import _check_disabled_apps


class DisabledAppsCheckTests(SimpleTestCase):
    def test_nothing_disabled_is_fine(self):
        _check_disabled_apps([])

    def test_the_full_documented_set_is_fine(self):
        _check_disabled_apps(
            [
                "payroll",
                "recruitment",
                "onboarding",
                "offboarding",
                "pms",
                "asset",
                "helpdesk",
                "project",
                "horilla_meet",
            ]
        )

    def test_core_app_is_refused(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "employee"):
            _check_disabled_apps(["employee"])

    def test_misspelt_app_is_refused(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "payrol"):
            _check_disabled_apps(["payrol"])

    def test_onboarding_must_go_with_recruitment(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "onboarding needs"):
            _check_disabled_apps(["recruitment", "horilla_meet"])

    def test_meet_must_go_with_pms(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "horilla_meet needs pms"):
            _check_disabled_apps(["pms"])
