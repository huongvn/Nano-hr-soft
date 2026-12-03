"""
Load check for access control (specs/004-access-control, T025).

Not auto-discovered (the file name does not start with "test"); run it on
purpose, with the owner's OK:

    docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \\
        python manage.py test biometric.tests.load_access --keepdb --noinput

1,000 employees enrolled on one terminal and one company-wide level: the
limits check and the bulk queueing must each stay under 2 s (plan.md).
"""

import time
from unittest.mock import patch

from django.test import TestCase

from biometric import access
from biometric.models import BiometricEmployees, EbknTerminal, EbknUserSync
from employee.models import Employee, EmployeeWorkInformation
from horilla.testkit.factories import make_company

from .access_fixtures import assign, make_level, make_schedule
from .ebkn_fixtures import make_terminal

PEOPLE = 1000
LIMIT_SECONDS = 2.0


class AccessLoadCheck(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = make_company("Load Access Ltd")
        cls.terminal = make_terminal(
            "LOAD-GATE", state=EbknTerminal.STATE_APPROVED, company_id=cls.company
        )
        employees = Employee.objects.bulk_create(
            [
                Employee(
                    employee_first_name=f"Load{n}",
                    employee_last_name="Person",
                    email=f"load{n}@access.test",
                    phone="9999999999",
                )
                for n in range(PEOPLE)
            ]
        )
        EmployeeWorkInformation.objects.bulk_create(
            [
                EmployeeWorkInformation(employee_id=e, company_id=cls.company)
                for e in employees
            ]
        )
        BiometricEmployees.objects.bulk_create(
            [
                BiometricEmployees(
                    device_id=cls.terminal.device, user_id=str(1000 + n), employee_id=e
                )
                for n, e in enumerate(employees)
            ]
        )

    def test_company_wide_level_on_1000_people(self):
        level = make_level(
            "Everyone",
            make_schedule(company=self.company),
            [self.terminal],
            self.company,
        )
        EbknUserSync.objects.all().delete()

        with patch("biometric.ebkn.wake.wake"):
            started = time.perf_counter()
            assign(level, company=self.company)  # signal -> bulk queueing
            marking = time.perf_counter() - started

        started = time.perf_counter()
        problems = access.check_limits(devices=[self.terminal.device])
        checking = time.perf_counter() - started

        print(
            f"\nLOAD {PEOPLE} people: queueing {marking:.2f}s, "
            f"limits check {checking:.2f}s, queued "
            f"{EbknUserSync.objects.filter(terminal=self.terminal).count()}"
        )
        self.assertEqual(problems, [])
        self.assertEqual(
            EbknUserSync.objects.filter(terminal=self.terminal).count(), PEOPLE
        )
        self.assertLess(marking, LIMIT_SECONDS)
        self.assertLess(checking, LIMIT_SECONDS)
