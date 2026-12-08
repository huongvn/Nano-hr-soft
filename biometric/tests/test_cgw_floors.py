"""Floors per person, validity window, direct mode (specs/005-cgw-lift-gateway, T025)."""

from datetime import date
from unittest.mock import patch

from django.test import TestCase

from biometric import access
from biometric.models import AccessControlSetting, AccessValidityOverride, CgwGateway

from .access_fixtures import (
    TODAY,
    AccessWorld,
    assign,
    make_level,
    make_schedule,
    set_work_dates,
)
from .cgw_fixtures import make_board, make_child_fid, make_floors, make_gateway


class FloorTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("flr")
        cls.gateway = make_gateway(company=cls.w.company)
        cls.fid = make_child_fid(cls.gateway)
        cls.board = make_board(cls.gateway)
        cls.floors = make_floors(cls.board)
        from .access_fixtures import enrol

        enrol(cls.fid, cls.w.lan, 1)
        enrol(cls.fid, cls.w.minh, 2)
        cls.schedule = make_schedule(company=cls.w.company)

    def floor_level(self, name, doors, **target):
        level = make_level(name, self.schedule, [], self.w.company)
        level.floors.set([self.floors[d] for d in doors])
        assign(level, **target)
        return level


class FloorsForTests(FloorTestBase):
    def test_union_over_employee_department_and_company_levels(self):
        self.floor_level("Lobby for all", [1], company=self.w.company)
        self.floor_level("Admin floor", [5], department=self.w.admin_dept)
        self.floor_level("Lan extra", [7], employee=self.w.lan)
        self.assertEqual(access.floors_for(self.w.lan, self.board), [1, 5, 7])
        self.assertEqual(access.floors_for(self.w.minh, self.board), [1])

    def test_no_level_means_no_floors(self):
        self.assertEqual(access.floors_for(self.w.lan, self.board), [])

    def test_only_people_on_the_same_gateway_count(self):
        people = access.lift_people(self.board)
        self.assertEqual(set(people), {"1", "2"})
        other_gw = make_gateway(serial="CGW-00000000F0AA", company=self.w.company)
        other_board = make_board(other_gw, serial="LIFT-00000000000FF0AA")
        self.assertEqual(access.lift_people(other_board), {})


@patch("biometric.access.today", return_value=TODAY)
class LiftWindowTests(FloorTestBase):
    def test_validity_off_gives_the_far_dates(self, _today):
        self.assertEqual(
            access.lift_window(self.w.lan),
            ("2000-01-01 00:00:00", "2099-12-31 23:00:00"),
        )

    def test_validity_on_ends_the_next_midnight(self, _today):
        AccessControlSetting.objects.create(
            company_id=self.w.company, validity_enabled=True
        )
        set_work_dates(self.w.lan, date(2026, 12, 1), date(2026, 12, 31))
        self.assertEqual(
            access.lift_window(self.w.lan),
            ("2026-12-01 00:00:00", "2027-01-01 00:00:00"),
        )
        AccessValidityOverride.objects.create(
            employee=self.w.lan, valid_to=date(2027, 3, 15)
        )
        self.assertEqual(
            access.lift_window(self.w.lan),
            ("2000-01-01 00:00:00", "2027-03-16 00:00:00"),
        )


class DirectModeTests(FloorTestBase):
    def test_warns_only_in_direct_mode_with_several_non_lobby_floors(self):
        self.assertFalse(access.direct_mode_warning(self.board, [1, 5, 7]))
        CgwGateway.objects.filter(pk=self.gateway.pk).update(lift_mode="direct")
        self.board.refresh_from_db()
        self.assertTrue(access.direct_mode_warning(self.board, [1, 5, 7]))
        self.assertFalse(access.direct_mode_warning(self.board, [1, 5]))
