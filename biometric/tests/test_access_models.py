"""Access-control model rules (specs/004-access-control, T008)."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from biometric.models import AccessAssignment, AccessValidityOverride

from .access_fixtures import AccessWorld, make_level, make_schedule, week


class AccessModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("mdl")
        cls.schedule = make_schedule(company=cls.w.company)
        cls.level = make_level("Gate", cls.schedule, [cls.w.gate], cls.w.company)

    def test_an_assignment_has_exactly_one_target(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AccessAssignment.objects.create(level=self.level)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AccessAssignment.objects.create(
                level=self.level, employee=self.w.lan, company=self.w.company
            )
        AccessAssignment.objects.create(level=self.level, employee=self.w.lan)

    def test_a_target_is_assigned_a_level_once(self):
        AccessAssignment.objects.create(level=self.level, department=self.w.admin_dept)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AccessAssignment.objects.create(
                level=self.level, department=self.w.admin_dept
            )

    def test_a_schedule_in_use_cannot_be_deleted(self):
        with self.assertRaises(ProtectedError):
            self.schedule.delete()

    def test_schedule_clean_sorts_and_validates(self):
        schedule = make_schedule(
            "Split", week(mon=[(780, 1140), (420, 720)]), self.w.company
        )
        schedule.full_clean()
        self.assertEqual(schedule.windows["0"], [[420, 720], [780, 1140]])
        schedule.windows = week(mon=[(420, 720), (700, 800)])
        with self.assertRaises(ValidationError):
            schedule.full_clean()

    def test_override_end_cannot_precede_start(self):
        from datetime import date

        override = AccessValidityOverride(
            employee=self.w.lan,
            valid_from=date(2026, 12, 3),
            valid_to=date(2026, 12, 1),
        )
        with self.assertRaises(ValidationError):
            override.full_clean()
