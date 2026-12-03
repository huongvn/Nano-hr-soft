"""
Effective access and terminal limits, vendor-neutral
(specs/004-access-control, T009 and T027).
"""

from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from biometric import access
from biometric.access_windows import (
    WindowError,
    clean_week,
    merge,
    slot_patterns,
    union,
)
from biometric.models import AccessControlSetting, AccessValidityOverride
from employee.models import EmployeeWorkInformation

from .access_fixtures import (
    OFFICE,
    TODAY,
    AccessWorld,
    assign,
    make_level,
    make_schedule,
    set_work_dates,
    week,
)


class WindowTests(SimpleTestCase):
    def test_bad_windows_are_rejected_with_every_reason(self):
        with self.assertRaises(WindowError) as caught:
            clean_week(
                week(
                    mon=[(600, 600)],
                    tue=[(420, 720), (700, 800)],
                    wed=[
                        (0, 60),
                        (60, 120),
                        (120, 180),
                        (180, 240),
                        (240, 300),
                        (300, 360),
                    ],
                )
            )
        text = " ".join(caught.exception.messages)
        self.assertIn("Monday", text)
        self.assertIn("Tuesday", text)
        self.assertIn("Wednesday", text)

    def test_touching_windows_are_allowed_and_sorted(self):
        cleaned = clean_week(week(mon=[(780, 1140), (420, 780)]))
        self.assertEqual(cleaned["0"], [[420, 780], [780, 1140]])

    def test_union_merges_overlapping_and_touching(self):
        self.assertEqual(merge([[420, 720], [660, 900], [900, 960]]), [[420, 960]])
        combined = union(
            [week(mon=[(420, 720)]), week(mon=[(780, 1140)], sun=[(0, 60)])]
        )
        self.assertEqual(combined["0"], [[420, 720], [780, 1140]])
        self.assertEqual(combined["6"], [[0, 60]])

    def test_slot_patterns_hold_the_ith_window_of_each_day(self):
        patterns = slot_patterns(
            {
                "0": [[420, 720], [780, 1140]],
                "1": [[420, 1140]],
                **{str(d): [] for d in range(2, 7)},
            }
        )
        self.assertEqual(len(patterns), 2)
        self.assertEqual(patterns[0][0], (420, 720))
        self.assertEqual(patterns[0][1], (420, 1140))
        self.assertEqual(patterns[1][0], (780, 1140))
        self.assertIsNone(patterns[1][1])


class EffectiveAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("eff")
        cls.office = make_schedule("Office", OFFICE, cls.w.company)
        cls.evening = make_schedule(
            "Evening", week(mon=[(1080, 1260)], sat=[(700, 900)]), cls.w.company
        )

    def test_no_level_is_unrestricted(self):
        self.assertIs(
            access.effective_windows(self.w.lan, self.w.gate.device),
            access.UNRESTRICTED,
        )

    def test_direct_department_and_company_coverage(self):
        level = make_level("Gate office", self.office, [self.w.gate], self.w.company)
        assign(level, department=self.w.admin_dept)
        self.assertEqual(
            access.effective_windows(self.w.lan, self.w.gate.device), OFFICE
        )
        # Minh is in the warehouse: not covered by the department assignment.
        self.assertIs(
            access.effective_windows(self.w.minh, self.w.gate.device),
            access.UNRESTRICTED,
        )
        assign(level, company=self.w.company)
        self.assertEqual(
            access.effective_windows(self.w.minh, self.w.gate.device), OFFICE
        )
        sources = {
            source
            for _level, source in access.levels_for(self.w.lan, self.w.gate.device)
        }
        self.assertEqual(sources, {"department", "company"})

    def test_levels_on_one_terminal_combine(self):
        assign(
            make_level("A", self.office, [self.w.gate], self.w.company),
            employee=self.w.lan,
        )
        assign(
            make_level("B", self.evening, [self.w.gate], self.w.company),
            employee=self.w.lan,
        )
        windows = access.effective_windows(self.w.lan, self.w.gate.device)
        self.assertEqual(windows["0"], [[420, 1260]])
        self.assertEqual(windows["5"], [[420, 900]])

    def test_a_terminal_no_level_covers_is_unrestricted(self):
        assign(
            make_level("Gate", self.office, [self.w.gate], self.w.company),
            employee=self.w.lan,
        )
        self.assertIs(
            access.effective_windows(self.w.lan, self.w.store.device),
            access.UNRESTRICTED,
        )

    def test_moving_department_moves_coverage(self):
        level = make_level("Admin", self.office, [self.w.gate], self.w.company)
        assign(level, department=self.w.admin_dept)
        EmployeeWorkInformation.objects.filter(employee_id=self.w.lan).update(
            department_id=self.w.store_dept
        )
        self.w.lan.refresh_from_db()
        self.assertIs(
            access.effective_windows(self.w.lan, self.w.gate.device),
            access.UNRESTRICTED,
        )

    def test_an_inactive_employee_is_not_covered(self):
        assign(
            make_level("Gate", self.office, [self.w.gate], self.w.company),
            employee=self.w.lan,
        )
        self.w.lan.is_active = False
        self.assertEqual(access.levels_for(self.w.lan, self.w.gate.device), [])


class LimitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("lim")

    def test_more_than_five_windows_a_day_is_refused(self):
        three = make_schedule(
            "Three", week(mon=[(0, 60), (120, 180), (240, 300)]), self.w.company
        )
        other = make_schedule(
            "Other three",
            week(mon=[(400, 460), (500, 560), (600, 660)]),
            self.w.company,
        )
        assign(
            make_level("L1", three, [self.w.gate], self.w.company), employee=self.w.lan
        )
        assign(
            make_level("L2", other, [self.w.gate], self.w.company), employee=self.w.lan
        )
        problems = access.check_limits(employees=[self.w.lan])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("Lan", problems[0])
        self.assertIn("Monday", problems[0])
        self.assertIn(self.w.gate.device.name, problems[0])

    def test_within_the_limits_there_is_no_problem(self):
        assign(
            make_level(
                "Office",
                make_schedule(company=self.w.company),
                [self.w.gate],
                self.w.company,
            ),
            company=self.w.company,
        )
        self.assertEqual(access.check_limits(devices=[self.w.gate.device]), [])

    def test_more_than_48_patterns_on_a_terminal_is_refused(self):
        # 49 people, each with a different one-window schedule.
        from horilla.testkit.factories import make_employee

        from .access_fixtures import enrol

        for n in range(49):
            person = make_employee(
                company=self.w.company, email=f"p{n}@lim.test", first_name=f"P{n}"
            )
            enrol(self.w.gate, person, 100 + n)
            schedule = make_schedule(f"S{n}", week(mon=[(n, n + 1)]), self.w.company)
            assign(
                make_level(f"L{n}", schedule, [self.w.gate], self.w.company),
                employee=person,
            )
        problems = access.check_limits(devices=[self.w.gate.device])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("48", problems[0])
        self.assertIn(self.w.gate.device.name, problems[0])


@patch("biometric.access.today", return_value=TODAY)
class ValidityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("val")

    def switch_on(self):
        AccessControlSetting.objects.update_or_create(
            company_id=self.w.company, defaults={"validity_enabled": True}
        )

    def test_off_until_the_company_switches_it_on(self, _today):
        set_work_dates(self.w.lan, date(2025, 1, 6), date(2026, 12, 1))
        self.assertEqual(access.validity(self.w.lan).source, "off")
        self.switch_on()
        validity = access.validity(self.w.lan)
        self.assertEqual(
            (validity.valid_from, validity.valid_to, validity.source),
            (date(2025, 1, 6), date(2026, 12, 1), "work_info"),
        )

    def test_an_override_wins_and_empty_sides_are_open(self, _today):
        self.switch_on()
        set_work_dates(self.w.lan, date(2025, 1, 6), date(2026, 12, 1))
        AccessValidityOverride.objects.create(
            employee=self.w.lan, valid_to=date(2027, 6, 30)
        )
        validity = access.validity(self.w.lan)
        self.assertEqual(
            (validity.valid_from, validity.valid_to, validity.source),
            (None, date(2027, 6, 30), "override"),
        )

    def test_status_today(self, _today):
        self.switch_on()
        set_work_dates(self.w.lan, date(2025, 1, 6), date(2026, 12, 2))
        set_work_dates(self.w.minh, date(2026, 12, 4), None)
        set_work_dates(self.w.hoa, None, date(2026, 12, 3))
        self.assertEqual(access.status_today(self.w.lan), "expired")
        self.assertEqual(access.status_today(self.w.minh), "not_yet_valid")
        self.assertEqual(access.status_today(self.w.hoa), "valid")

    def test_review_lists_enrolled_people_outside_their_dates(self, _today):
        set_work_dates(self.w.lan, date(2025, 1, 6), date(2026, 12, 2))
        set_work_dates(self.w.minh, date(2026, 12, 4), None)
        rows = access.review_list(self.w.company)
        self.assertEqual(
            sorted((row.employee.pk, row.status) for row in rows),
            sorted([(self.w.lan.pk, "expired"), (self.w.minh.pk, "not_yet_valid")]),
        )
