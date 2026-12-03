"""
Access Control screens (specs/004-access-control, T012, T030, T036):
permissions, schedules, levels, validity and the employee access view.
"""

from datetime import date
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from base.models import Company
from biometric.models import (
    AccessAssignment,
    AccessControlSetting,
    AccessLevel,
    AccessSchedule,
    AccessValidityOverride,
    EbknUserState,
    EbknUserSync,
)
from horilla.testkit.factories import make_company

from .access_fixtures import (
    TODAY,
    AccessWorld,
    assign,
    make_level,
    make_schedule,
    set_work_dates,
    week,
)
from .ebkn_fixtures import make_terminal


def schedule_post(name="Office hours", **days):
    data = {"name": name}
    for day in range(7):
        data[f"day_{day}"] = days.get(f"day_{day}", "")
    return data


class AccessViewBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("vw")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.client.force_login(self.w.manager)


class PermissionTests(AccessViewBase):
    def test_writes_need_the_access_control_permission(self):
        schedule = make_schedule(company=self.w.company)
        level = make_level("Gate", schedule, [self.w.gate], self.w.company)
        self.client.force_login(self.w.viewer)
        posts = [
            (
                reverse("access-schedule-create"),
                schedule_post("X", day_0="07:00-08:00"),
            ),
            (reverse("access-schedule-edit", args=[schedule.pk]), schedule_post("Y")),
            (reverse("access-schedule-delete", args=[schedule.pk]), {}),
            (reverse("access-level-create"), {"name": "Z"}),
            (reverse("access-level-edit", args=[level.pk]), {"name": "Z"}),
            (reverse("access-level-delete", args=[level.pk]), {}),
            (
                reverse("access-validity-switch"),
                {"company_id": self.w.company.pk, "on": "1"},
            ),
            (
                reverse("access-override", args=[self.w.lan.pk]),
                {"valid_to": "2027-01-01"},
            ),
        ]
        # Horilla refuses by redirecting back (or 403 for HTMX); nothing changes.
        for url, data in posts:
            self.assertIn(self.client.post(url, data).status_code, (302, 403), url)
        self.assertEqual(AccessSchedule.objects.count(), 1)
        self.assertEqual(AccessLevel.objects.get().name, "Gate")
        self.assertFalse(AccessControlSetting.objects.exists())
        self.assertFalse(AccessValidityOverride.objects.exists())

    def test_a_user_without_any_permission_cannot_open_the_page(self):
        self.client.force_login(self.w.nobody)
        # Horilla refuses a GET by redirecting, a POST with 403.
        self.assertIn(
            self.client.get(reverse("access-control")).status_code, (302, 403)
        )

    def test_pages_render_and_change_nothing(self):
        make_level(
            "Gate", make_schedule(company=self.w.company), [self.w.gate], self.w.company
        )
        EbknUserSync.objects.all().delete()
        for tab in ("schedules", "levels", "validity"):
            response = self.client.get(reverse("access-control") + f"?tab={tab}")
            self.assertEqual(response.status_code, 200, tab)
            self.assertNotContains(response, "Horilla")
        for name in ("access-schedule-create", "access-level-create"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertFalse(EbknUserSync.objects.exists())


class EmployeeSearchTests(AccessViewBase):
    def test_check_with_no_employee_goes_back_with_a_message(self):
        for query in ("", "?employee=", "?employee=abc"):
            response = self.client.get(
                reverse("access-employee-search") + query, follow=True
            )
            self.assertEqual(response.status_code, 200, query)
            self.assertContains(response, "Choose an employee first.")

    def test_check_with_an_employee_opens_their_access(self):
        response = self.client.get(
            reverse("access-employee-search") + f"?employee={self.w.lan.pk}"
        )
        self.assertRedirects(
            response,
            reverse("access-employee", args=[self.w.lan.pk]),
            fetch_redirect_response=False,
        )


class ScheduleViewTests(AccessViewBase):
    def test_create_edit_and_delete(self):
        response = self.client.post(
            reverse("access-schedule-create"),
            schedule_post(day_0="13:00-19:00, 07:00-12:00", day_5="07:00-12:00"),
        )
        self.assertEqual(response.status_code, 302)
        schedule = AccessSchedule.objects.get(name="Office hours")
        self.assertEqual(schedule.windows["0"], [[420, 720], [780, 1140]])
        self.assertEqual(schedule.windows["5"], [[420, 720]])

        self.client.post(
            reverse("access-schedule-edit", args=[schedule.pk]),
            schedule_post("Office hours", day_0="08:00-17:00"),
        )
        schedule.refresh_from_db()
        self.assertEqual(schedule.windows["0"], [[480, 1020]])
        self.client.post(reverse("access-schedule-delete", args=[schedule.pk]))
        self.assertFalse(AccessSchedule.objects.exists())

    def test_invalid_windows_are_shown_and_not_saved(self):
        response = self.client.post(
            reverse("access-schedule-create"),
            schedule_post(day_0="07:00-12:00, 11:00-13:00", day_1="18:00-08:00"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "overlap")
        self.assertContains(response, "Tuesday")
        self.assertFalse(AccessSchedule.objects.exists())

    def test_an_empty_week_needs_confirmation(self):
        response = self.client.post(
            reverse("access-schedule-create"), schedule_post("Never")
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AccessSchedule.objects.exists())
        data = schedule_post("Never")
        data["confirm_never"] = "on"
        self.client.post(reverse("access-schedule-create"), data)
        self.assertTrue(AccessSchedule.objects.filter(name="Never").exists())

    def test_a_schedule_in_use_is_not_deleted(self):
        schedule = make_schedule(company=self.w.company)
        make_level("Main gate – office", schedule, [self.w.gate], self.w.company)
        response = self.client.post(
            reverse("access-schedule-delete", args=[schedule.pk]), follow=True
        )
        self.assertContains(response, "Main gate – office")
        self.assertTrue(AccessSchedule.objects.filter(pk=schedule.pk).exists())


class LevelViewTests(AccessViewBase):
    def level_post(self, schedule, **extra):
        data = {
            "name": "Main gate – office",
            "company_id": self.w.company.pk,
            "schedule": schedule.pk,
            "devices": [self.w.gate.device.pk],
        }
        data.update(extra)
        return data

    def test_create_with_assignments(self):
        schedule = make_schedule(company=self.w.company)
        response = self.client.post(
            reverse("access-level-create"),
            self.level_post(
                schedule,
                employees=[self.w.minh.pk],
                departments=[self.w.admin_dept.pk],
            ),
        )
        self.assertEqual(
            response.status_code, 302, getattr(response, "content", b"")[:500]
        )
        level = AccessLevel.objects.get()
        self.assertEqual(list(level.devices.all()), [self.w.gate.device])
        self.assertEqual(
            {a.source for a in level.assignments.all()}, {"employee", "department"}
        )
        self.assertTrue(EbknUserSync.objects.filter(terminal=self.w.gate).exists())

        # Editing replaces the assignments.
        self.client.post(
            reverse("access-level-edit", args=[level.pk]),
            self.level_post(schedule, companies=[self.w.company.pk]),
        )
        self.assertEqual(
            list(level.assignments.values_list("company_id", flat=True)),
            [self.w.company.pk],
        )

    def test_a_save_over_the_limits_is_refused_whole(self):
        busy = make_schedule(
            "Busy",
            week(mon=[(0, 60), (120, 180), (240, 300), (360, 420)]),
            self.w.company,
        )
        other = make_schedule("Two", week(mon=[(500, 560), (600, 660)]), self.w.company)
        assign(
            make_level("Busy", busy, [self.w.gate], self.w.company), employee=self.w.lan
        )
        EbknUserSync.objects.all().delete()
        response = self.client.post(
            reverse("access-level-create"),
            self.level_post(other, name="Two more", employees=[self.w.lan.pk]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not saved")
        self.assertContains(response, "Monday")
        self.assertFalse(AccessLevel.objects.filter(name="Two more").exists())
        self.assertEqual(AccessAssignment.objects.count(), 1)
        self.assertFalse(EbknUserSync.objects.exists())

    def test_the_wizard_opens_on_the_step_with_the_error(self):
        schedule = make_schedule(company=self.w.company)
        no_devices = self.level_post(schedule)
        no_devices.pop("devices")
        response = self.client.post(reverse("access-level-create"), no_devices)
        self.assertEqual(response.context["start_step"], 2)
        no_name = self.level_post(schedule, name="")
        response = self.client.post(reverse("access-level-create"), no_name)
        self.assertEqual(response.context["start_step"], 1)
        self.assertEqual(
            self.client.get(reverse("access-level-create")).context["start_step"], 1
        )

    def test_the_stepper_marks_finished_steps(self):
        make_schedule(company=self.w.company)
        steps = self.client.get(reverse("access-control")).context["steps"]
        self.assertEqual(
            [(s["key"], s["state"]) for s in steps],
            [("schedules", "current"), ("levels", "todo"), ("validity", "todo")],
        )
        steps = self.client.get(reverse("access-control") + "?tab=levels").context[
            "steps"
        ]
        self.assertEqual(steps[0]["state"], "done")

    def test_choices_exclude_other_companies(self):
        other = make_company("Elsewhere Ltd")
        foreign = make_terminal("vw-FOREIGN", state="approved", company_id=other)
        self.client.cookies.load({})
        session = self.client.session
        session["selected_company"] = str(self.w.company.pk)
        session.save()
        response = self.client.get(reverse("access-level-create"))
        self.assertContains(response, self.w.gate.device.name)
        self.assertNotContains(response, foreign.device.name)
        self.assertTrue(Company.objects.filter(pk=other.pk).exists())

    def test_delete_a_level_requeues_its_people(self):
        level = make_level(
            "Gate", make_schedule(company=self.w.company), [self.w.gate], self.w.company
        )
        assign(level, employee=self.w.lan)
        EbknUserSync.objects.all().delete()
        self.client.post(reverse("access-level-delete", args=[level.pk]))
        self.assertFalse(AccessLevel.objects.exists())
        self.assertTrue(
            EbknUserSync.objects.filter(terminal=self.w.gate, user_id="1").exists()
        )


@patch("biometric.access.today", return_value=TODAY)
class ValidityViewTests(AccessViewBase):
    def test_switch_on_review_lists_people_outside_their_dates(self, _today):
        set_work_dates(self.w.lan, date(2025, 1, 6), date(2026, 12, 2))
        response = self.client.get(
            reverse("access-validity-review", args=[self.w.company.pk])
        )
        self.assertContains(response, "Lan")
        self.assertNotContains(response, "Minh Lê")
        self.client.post(
            reverse("access-validity-switch"),
            {"company_id": self.w.company.pk, "on": "1"},
        )
        self.assertTrue(
            AccessControlSetting.objects.get(company_id=self.w.company).validity_enabled
        )
        self.client.post(
            reverse("access-validity-switch"),
            {"company_id": self.w.company.pk, "on": "0"},
        )
        self.assertFalse(
            AccessControlSetting.objects.get(company_id=self.w.company).validity_enabled
        )

    def test_override_create_edit_and_remove(self, _today):
        url = reverse("access-override", args=[self.w.lan.pk])
        self.client.post(url, {"valid_from": "", "valid_to": "2027-01-31"})
        self.assertEqual(
            AccessValidityOverride.objects.get(employee=self.w.lan).valid_to,
            date(2027, 1, 31),
        )
        self.client.post(url, {"valid_from": "2026-12-01", "valid_to": "2027-02-28"})
        self.assertEqual(
            AccessValidityOverride.objects.get(employee=self.w.lan).valid_from,
            date(2026, 12, 1),
        )
        self.client.post(url, {"remove": "1"})
        self.assertFalse(AccessValidityOverride.objects.exists())


@patch("biometric.access.today", return_value=TODAY)
class EmployeeAccessViewTests(AccessViewBase):
    def test_shows_levels_sources_windows_dates_and_sync(self, _today):
        office = make_schedule(company=self.w.company)
        evening = make_schedule("Evening", week(mon=[(1140, 1260)]), self.w.company)
        assign(
            make_level("Admin gate", office, [self.w.gate], self.w.company),
            department=self.w.admin_dept,
        )
        assign(
            make_level("Late shift", evening, [self.w.gate], self.w.company),
            employee=self.w.lan,
        )
        AccessControlSetting.objects.create(
            company_id=self.w.company, validity_enabled=True
        )
        set_work_dates(self.w.lan, date(2025, 1, 6), date(2026, 12, 31))
        self.client.force_login(self.w.viewer)
        response = self.client.get(reverse("access-employee", args=[self.w.lan.pk]))
        self.assertEqual(response.status_code, 200)
        text = response.content.decode()
        for expected in (
            "Admin gate",
            "Late shift",
            "Department",
            "Employee",
            "07:00",
            "21:00",
            "2026-12-31",
            "Work information",
            "Unrestricted",
        ):
            self.assertIn(expected, text)
        # The store terminal: enrolled, no level covers it.
        self.assertIn(self.w.store.device.name, text)
        self.assertContains(response, "Waiting")

        # As after a drain: zones allocated, the terminal holds the rules.
        EbknUserSync.objects.all().delete()
        from biometric import access
        from biometric.ebkn import access as ebkn_access

        for terminal in (self.w.gate, self.w.store):
            mapping = self.w.mappings[(terminal.pk, self.w.lan.pk)]
            windows = access.effective_windows(self.w.lan, terminal.device)
            EbknUserState.objects.update_or_create(
                mapping=mapping,
                defaults={
                    "result": "synced",
                    "time_sets": ebkn_access.time_sets(terminal, windows),
                    "period": ebkn_access.period_value(access.validity(self.w.lan)),
                },
            )
        response = self.client.get(reverse("access-employee", args=[self.w.lan.pk]))
        self.assertContains(response, "In sync")

    def test_usage_lists_on_schedule_and_level_pages(self, _today):
        office = make_schedule(company=self.w.company)
        level = make_level("Admin gate", office, [self.w.gate], self.w.company)
        assign(level, department=self.w.admin_dept)
        response = self.client.get(reverse("access-schedule-edit", args=[office.pk]))
        self.assertContains(response, "Admin gate")
        response = self.client.get(reverse("access-level-edit", args=[level.pk]))
        self.assertContains(response, self.w.admin_dept.department)

    def test_a_user_without_the_view_permission_is_refused(self, _today):
        self.client.force_login(self.w.nobody)
        response = self.client.get(reverse("access-employee", args=[self.w.lan.pk]))
        self.assertIn(response.status_code, (302, 403))
        self.assertNotContains(response, "Admin gate", status_code=response.status_code)


class AccessMenuTests(AccessViewBase):
    """Access Control is a top-level menu after Attendance (T047)."""

    def menu_names(self, user):
        from django.test import RequestFactory

        from horilla.config import get_MENUS

        self.client.force_login(user)
        request = RequestFactory().get("/")
        request.user = user
        request.session = self.client.session
        return [m["menu"] for m in get_MENUS(request)["sidebar"]]

    def test_the_menu_follows_attendance_for_permitted_users(self):
        for user in (self.w.manager, self.w.viewer):
            names = [str(n) for n in self.menu_names(user)]
            self.assertIn("Access Control", names)
        self.assertNotIn(
            "Access Control", [str(n) for n in self.menu_names(self.w.nobody)]
        )

    def test_each_step_has_its_own_page(self):
        for name, title in (
            ("access-schedules", "New schedule"),
            ("access-levels", "New access level"),
            ("access-validity", "Review and switch on"),
        ):
            response = self.client.get(reverse(name))
            self.assertContains(response, title)
            self.assertContains(response, 'aria-current="step"')
