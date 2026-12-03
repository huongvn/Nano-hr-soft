"""
Every change that alters effective access queues exactly the affected
terminal users (specs/004-access-control, T011 and T029).
"""

from datetime import date
from unittest.mock import patch

from django.test import TestCase

from biometric.models import (
    AccessAssignment,
    AccessControlSetting,
    AccessValidityOverride,
    EbknUserSync,
)
from employee.models import EmployeeWorkInformation

from .access_fixtures import AccessWorld, assign, make_level, make_schedule, week


class AccessSignalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("sig")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        EbknUserSync.objects.all().delete()

    def queued(self):
        rows = EbknUserSync.objects.values_list("terminal_id", "user_id")
        return {(t, u) for t, u in rows}

    def pairs(self, *items):
        """items: (terminal, employee) -> {(terminal.pk, user_id)}"""
        return {(t.pk, self.w.mappings[(t.pk, e.pk)].user_id) for t, e in items}

    def fresh(self):
        EbknUserSync.objects.all().delete()

    def test_assignment_added_and_removed(self):
        level = make_level(
            "Gate", make_schedule(company=self.w.company), [self.w.gate], self.w.company
        )
        self.fresh()
        assignment = assign(level, employee=self.w.lan)
        self.assertEqual(self.queued(), self.pairs((self.w.gate, self.w.lan)))
        self.fresh()
        assignment.delete()
        self.assertEqual(self.queued(), self.pairs((self.w.gate, self.w.lan)))

    def test_department_assignment_marks_its_members_only(self):
        level = make_level(
            "Gate", make_schedule(company=self.w.company), [self.w.gate], self.w.company
        )
        self.fresh()
        assign(level, department=self.w.admin_dept)
        self.assertEqual(
            self.queued(),
            self.pairs((self.w.gate, self.w.lan), (self.w.gate, self.w.hoa)),
        )

    def test_schedule_edit_marks_its_levels_people(self):
        schedule = make_schedule(company=self.w.company)
        assign(
            make_level("Gate", schedule, [self.w.gate], self.w.company),
            employee=self.w.minh,
        )
        self.fresh()
        schedule.windows = week(mon=[(480, 1020)])
        schedule.save()
        self.assertEqual(self.queued(), self.pairs((self.w.gate, self.w.minh)))

    def test_level_terminals_and_schedule_changes(self):
        level = make_level(
            "Gate", make_schedule(company=self.w.company), [self.w.gate], self.w.company
        )
        assign(level, employee=self.w.lan)
        self.fresh()
        level.devices.add(self.w.store.device)
        self.assertEqual(self.queued(), self.pairs((self.w.store, self.w.lan)))
        self.fresh()
        level.devices.remove(self.w.gate.device)
        self.assertEqual(self.queued(), self.pairs((self.w.gate, self.w.lan)))
        self.fresh()
        level.schedule = make_schedule("Other", week(sun=[(0, 60)]), self.w.company)
        level.save()
        self.assertEqual(self.queued(), self.pairs((self.w.store, self.w.lan)))
        self.fresh()
        level.delete()
        self.assertEqual(self.queued(), self.pairs((self.w.store, self.w.lan)))

    def test_moving_department_marks_the_employee_everywhere(self):
        work = EmployeeWorkInformation.objects.get(employee_id=self.w.lan)
        work.department_id = self.w.store_dept
        work.save()
        self.assertEqual(
            self.queued(),
            self.pairs((self.w.gate, self.w.lan), (self.w.store, self.w.lan)),
        )
        self.fresh()
        work.basic_salary = 123  # not an access field
        work.save()
        self.assertEqual(self.queued(), set())

    def test_company_wide_assignment_is_marked_in_bulk(self):
        from horilla.testkit.factories import make_employee

        from .access_fixtures import enrol

        for n in range(60):
            person = make_employee(company=self.w.company, email=f"b{n}@sig.test")
            enrol(self.w.gate, person, 500 + n)
        level = make_level(
            "All", make_schedule(company=self.w.company), [self.w.gate], self.w.company
        )
        self.fresh()
        with self.assertNumQueriesLess(40):
            assign(level, company=self.w.company)
        self.assertEqual(len(self.queued()), 63)

    def assertNumQueriesLess(self, limit):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        test = self

        class _Ctx(CaptureQueriesContext):
            def __exit__(self, *exc):
                super().__exit__(*exc)
                test.assertLess(len(self.captured_queries), limit, "too many queries")

        return _Ctx(connection)

    # -- validity (US2) ----------------------------------------------------

    def test_work_dates_override_and_switch(self):
        work = EmployeeWorkInformation.objects.get(employee_id=self.w.lan)
        work.contract_end_date = date(2026, 12, 31)
        work.save()
        self.assertEqual(
            self.queued(),
            self.pairs((self.w.gate, self.w.lan), (self.w.store, self.w.lan)),
        )
        self.fresh()
        override = AccessValidityOverride.objects.create(
            employee=self.w.minh, valid_to=date(2027, 1, 1)
        )
        self.assertEqual(
            self.queued(),
            self.pairs((self.w.gate, self.w.minh), (self.w.store, self.w.minh)),
        )
        self.fresh()
        override.delete()
        self.assertEqual(len(self.queued()), 2)
        self.fresh()
        AccessControlSetting.objects.create(
            company_id=self.w.company, validity_enabled=True
        )
        self.assertEqual(len(self.queued()), 6)  # 3 people x 2 terminals

    def test_assignment_queryset_is_unchanged_for_other_devices(self):
        # A non-EBKN device on a level never queues anything.
        from biometric.models import BiometricDevices

        zk = BiometricDevices.objects.create(
            name="ZK", machine_type="zk", company_id=self.w.company
        )
        level = make_level(
            "ZK", make_schedule(company=self.w.company), [zk], self.w.company
        )
        self.fresh()
        AccessAssignment.objects.create(level=level, company=self.w.company)
        self.assertEqual(self.queued(), set())
