"""
Migration 0003 makes "Canopi" the default theme and leaves company choices alone
(spec 001-ui-style data-model.md "State transitions"; constitution IV).
"""

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from horilla_theme import brand

APP = "horilla_theme"
BEFORE = (APP, "0002_alter_companytheme_is_active_and_more")
AFTER = (APP, "0003_canopi_default_theme")
CORAL_OLD = "Coral Red Theme (Default)"
CORAL_NEW = "Coral Red Theme"


class CanopiThemeMigrationTests(TransactionTestCase):
    def _migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def _seed_legacy(self, apps, company_theme_name=None):
        Theme = apps.get_model(APP, "HorillaColorTheme")
        Theme.objects.all().delete()
        colours = {k: "#000000" for k in brand.CANOPI_THEME}
        Theme.objects.create(name=CORAL_OLD, is_default=True, **colours)
        Theme.objects.create(name="Ocean Blue Theme", is_default=False, **colours)
        if company_theme_name:
            theme = Theme.objects.get(name=company_theme_name)
            CompanyTheme = apps.get_model(APP, "CompanyTheme")
            Company = apps.get_model("base", "Company")
            company = Company.objects.create(
                company="Acme",
                hq=True,
                address="x",
                country="x",
                state="x",
                city="x",
                zip="0",
            )
            CompanyTheme.objects.create(company=company, theme=theme)

    def tearDown(self):
        self._migrate(AFTER)  # leave the schema/data at the latest state

    def test_forward_sets_canopi_default_and_keeps_company_choice(self):
        apps = self._migrate(BEFORE)
        self._seed_legacy(apps, company_theme_name="Ocean Blue Theme")
        apps = self._migrate(AFTER)
        Theme = apps.get_model(APP, "HorillaColorTheme")
        defaults = list(Theme.objects.filter(is_default=True))
        self.assertEqual([t.name for t in defaults], ["Canopi"])
        canopi = defaults[0]
        for field, value in brand.CANOPI_THEME.items():
            self.assertEqual(getattr(canopi, field).lower(), value, field)
        self.assertTrue(Theme.objects.filter(name=CORAL_NEW, is_default=False).exists())
        self.assertFalse(Theme.objects.filter(name=CORAL_OLD).exists())
        CompanyTheme = apps.get_model(APP, "CompanyTheme")
        self.assertEqual(CompanyTheme.objects.get().theme.name, "Ocean Blue Theme")

    def test_backward_restores_coral(self):
        apps = self._migrate(BEFORE)
        self._seed_legacy(apps)
        self._migrate(AFTER)
        apps = self._migrate(BEFORE)
        Theme = apps.get_model(APP, "HorillaColorTheme")
        self.assertEqual(
            [t.name for t in Theme.objects.filter(is_default=True)], [CORAL_OLD]
        )
        self.assertFalse(Theme.objects.filter(name="Canopi").exists())

    def test_backward_keeps_canopi_when_a_company_uses_it(self):
        apps = self._migrate(BEFORE)
        self._seed_legacy(apps)
        apps = self._migrate(AFTER)
        Theme = apps.get_model(APP, "HorillaColorTheme")
        CompanyTheme = apps.get_model(APP, "CompanyTheme")
        Company = apps.get_model("base", "Company")
        company = Company.objects.create(
            company="Acme",
            hq=True,
            address="x",
            country="x",
            state="x",
            city="x",
            zip="0",
        )
        CompanyTheme.objects.create(
            company=company, theme=Theme.objects.get(name="Canopi")
        )
        apps = self._migrate(BEFORE)
        Theme = apps.get_model(APP, "HorillaColorTheme")
        canopi = Theme.objects.get(name="Canopi")
        self.assertFalse(canopi.is_default)
        self.assertTrue(Theme.objects.get(name=CORAL_OLD).is_default)

    def test_fresh_install_seeds_every_theme_with_canopi_default(self):
        """On an empty table 0003 does nothing, so the seeder still creates them all."""
        apps = self._migrate(BEFORE)
        apps.get_model(APP, "HorillaColorTheme").objects.all().delete()
        apps = self._migrate(AFTER)
        self.assertFalse(apps.get_model(APP, "HorillaColorTheme").objects.exists())

        from django.apps import apps as live_apps

        from horilla_theme.models import THEMES_DATA, HorillaColorTheme
        from horilla_theme.signals import create_default_themes

        create_default_themes(sender=live_apps.get_app_config(APP))
        self.assertEqual(HorillaColorTheme.objects.count(), len(THEMES_DATA))
        self.assertEqual(
            list(
                HorillaColorTheme.objects.filter(is_default=True).values_list(
                    "name", flat=True
                )
            ),
            ["Canopi"],
        )
