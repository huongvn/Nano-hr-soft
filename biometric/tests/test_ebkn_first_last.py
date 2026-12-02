"""First in, last out direction (specs/002-ebkn-faceid FR-007a, T042)."""

from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from attendance.models import Attendance, AttendanceActivity
from base.models import EmployeeShift, EmployeeShiftDay, EmployeeShiftSchedule
from biometric.ebkn import codec, logs
from biometric.forms import BiometricDeviceForm
from biometric.models import BiometricEmployees
from horilla.testkit.factories import make_company, make_employee

from .ebkn_fixtures import make_terminal

DAY = date(2026, 11, 23)  # a Monday in the past


def at(day, hh, mm=0):
    return timezone.make_aware(datetime.combine(day, time(hh, mm)))


def make_shift(company, name, start, end):
    shift = EmployeeShift.objects.create(employee_shift=name)
    shift.company_id.add(company)
    for day in EmployeeShiftDay.objects.all():
        EmployeeShiftSchedule.objects.create(
            shift_id=shift,
            day=day,
            start_time=start,
            end_time=end,
            minimum_working_hour="08:00",
        )
    return shift


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class FirstInLastOutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        company = make_company("First Last Ltd")
        cls.day_shift = make_shift(company, "Day", time(8), time(17))
        cls.night_shift = make_shift(company, "Night", time(22), time(6))
        cls.employee = make_employee(
            company=company, email="fl@ebkn.test", shift=cls.day_shift
        )
        cls.night_worker = make_employee(
            company=company, email="night@ebkn.test", shift=cls.night_shift
        )

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.terminal = make_terminal(
            "FL-1", state="approved", device_direction="first_last"
        )
        BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="1", employee_id=self.employee
        )
        BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="2", employee_id=self.night_worker
        )
        self.next_id = 0

    def punch(self, moment, user="1", stat="DutyOff"):
        self.next_id += 1
        log, _created = logs.store_log(
            self.terminal.pk,
            {
                "LogID": str(self.next_id),
                "UserID": user,
                "Time": codec.format_device_time(moment),
                "AttendStat": stat,
                "Action": "FACE",
            },
        )
        logs.apply_log(log.pk)
        log.refresh_from_db()
        return log

    def day_of(self, employee, day):
        activities = list(
            AttendanceActivity.objects.filter(
                employee_id=employee, attendance_date=day
            ).order_by("in_datetime")
        )
        attendance = Attendance.objects.filter(
            employee_id=employee, attendance_date=day
        ).first()
        return activities, attendance

    def assert_day(self, employee, day, start, end, worked=None):
        activities, attendance = self.day_of(employee, day)
        self.assertEqual(len(activities), 1, activities)
        self.assertEqual(activities[0].in_datetime, start)
        self.assertEqual(activities[0].out_datetime, end)
        local_in = timezone.localtime(start)
        self.assertEqual(attendance.attendance_clock_in, local_in.time())
        if end is None:
            self.assertIsNone(attendance.attendance_clock_out)
        else:
            self.assertEqual(
                attendance.attendance_clock_out.strftime("%H:%M"),
                timezone.localtime(end).strftime("%H:%M"),
            )
        if worked:
            self.assertEqual(attendance.attendance_worked_hour, worked)

    def test_first_is_in_last_is_out(self):
        for hh, mm in ((8, 0), (12, 0), (13, 0), (17, 30)):
            log = self.punch(at(DAY, hh, mm))
            self.assertTrue(log.applied, log.apply_error)
        self.assert_day(self.employee, DAY, at(DAY, 8), at(DAY, 17, 30), "09:30")

    def test_single_punch_stays_checked_in(self):
        self.punch(at(DAY, 8, 5))
        self.assert_day(self.employee, DAY, at(DAY, 8, 5), None)

    def test_arrival_order_does_not_matter(self):
        for hh in (17, 8, 12):
            self.punch(at(DAY, hh, 30 if hh == 17 else 0))
        self.assert_day(self.employee, DAY, at(DAY, 8), at(DAY, 17, 30), "09:30")

    def test_repeat_application_changes_nothing(self):
        first = self.punch(at(DAY, 8))
        self.punch(at(DAY, 17))
        logs.apply_log(first.pk)  # already applied: a no-op
        self.assert_day(self.employee, DAY, at(DAY, 8), at(DAY, 17), "09:00")

    def test_night_shift_spans_midnight(self):
        self.punch(at(DAY, 22), user="2")
        self.punch(at(DAY + timedelta(days=1), 6, 15), user="2")
        self.assert_day(
            self.night_worker, DAY, at(DAY, 22), at(DAY + timedelta(days=1), 6, 15)
        )
        self.assertFalse(
            AttendanceActivity.objects.filter(
                employee_id=self.night_worker, attendance_date=DAY + timedelta(days=1)
            ).exists()
        )

    def test_late_log_for_an_earlier_day_changes_that_day(self):
        next_day = DAY + timedelta(days=1)
        self.punch(at(DAY, 8))
        self.punch(at(DAY, 17))
        self.punch(at(next_day, 8))  # the latest attendance is now next_day
        self.punch(at(DAY, 18))  # arrives late (offline backlog or re-fetch)
        self.assert_day(self.employee, DAY, at(DAY, 8), at(DAY, 18), "10:00")
        self.assert_day(self.employee, next_day, at(next_day, 8), None)

    def test_correcting_a_wrong_log_moves_the_times_back(self):
        """Live test 2026-12-02: a terminal an hour fast sent 17:09 for 16:09."""
        wrong = self.punch(at(DAY, 17, 9))
        self.punch(at(DAY, 16, 19))
        self.assert_day(self.employee, DAY, at(DAY, 16, 19), at(DAY, 17, 9))
        from biometric.models import EbknLog

        EbknLog.objects.filter(pk=wrong.pk).update(punched_at=at(DAY, 16, 9))
        wrong.refresh_from_db()
        logs._apply_first_last(wrong, self.employee)
        self.assert_day(self.employee, DAY, at(DAY, 16, 9), at(DAY, 16, 19), "00:10")

    def test_non_attendance_actions_do_not_move_the_times(self):
        self.punch(at(DAY, 8))
        self.punch(at(DAY, 17))
        log, _ = logs.store_log(
            self.terminal.pk,
            {
                "LogID": "99",
                "UserID": "1",
                "Time": codec.format_device_time(at(DAY, 19)),
                "Action": "VerifyFail",
            },
        )
        logs.apply_log(log.pk)
        self.assert_day(self.employee, DAY, at(DAY, 8), at(DAY, 17))


class FirstLastFormTests(TestCase):
    def form(self, machine_type, **extra):
        data = {
            "name": "Door",
            "machine_type": machine_type,
            "device_direction": "first_last",
            "machine_ip": "10.0.0.2",
            "port": "4370",
            "zk_password": "0",
            "ebkn_serial_no": "FORM-1",
        }
        data.update(extra)
        return BiometricDeviceForm(data=data)

    def test_refused_for_other_brands(self):
        form = self.form("zk")
        self.assertFalse(form.is_valid())
        self.assertIn("device_direction", form.errors)

    def test_allowed_for_ebkn(self):
        form = self.form("ebkn")
        form.is_valid()
        self.assertNotIn("device_direction", form.errors)


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class LateArrivalReevaluationTests(TestCase):
    """FR-007b: the three examples from the 2026-12-02 discussion."""

    @classmethod
    def setUpTestData(cls):
        from employee.models import EmployeeWorkInformation

        cls.company = make_company("Late Ltd")
        cls.office = make_shift(cls.company, "Office", time(8), time(17))
        cls.morning = make_shift(cls.company, "Morning", time(6), time(14))
        cls.employee = make_employee(company=cls.company, email="late@ebkn.test")
        EmployeeWorkInformation.objects.filter(employee_id=cls.employee).update(
            shift_id=None
        )

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        today = patch("biometric.ebkn.logs.current_day", return_value=DAY)
        today.start()
        self.addCleanup(today.stop)
        self.terminal = make_terminal(
            "LATE-1", state="approved", device_direction="first_last"
        )
        BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="1", employee_id=self.employee
        )
        self.next_id = 0

    def punch(self, moment):
        self.next_id += 1
        log, _ = logs.store_log(
            self.terminal.pk,
            {
                "LogID": str(self.next_id),
                "UserID": "1",
                "Time": codec.format_device_time(moment),
                "Action": "FACE",
            },
        )
        logs.apply_log(log.pk)

    def set_shift(self, shift):
        from employee.models import EmployeeWorkInformation

        EmployeeWorkInformation.objects.filter(employee_id=self.employee).update(
            shift_id=shift
        )
        self.employee.refresh_from_db()

    def marks(self, day=DAY):
        attendance = Attendance.objects.get(
            employee_id=self.employee, attendance_date=day
        )
        return (
            sorted(attendance.late_come_early_out.values_list("type", flat=True)),
            attendance,
        )

    def test_shift_assigned_after_the_first_scan(self):
        self.punch(at(DAY, 9, 0))  # no shift yet: nothing to be late against
        self.assertEqual(self.marks()[0], [])
        self.set_shift(self.office)
        self.punch(at(DAY, 17, 30))
        marks, attendance = self.marks()
        self.assertEqual(marks, ["late_come"])
        self.assertEqual(attendance.shift_id, self.office)
        self.assertEqual(attendance.minimum_hour, "08:00")

    def test_wrong_shift_corrected_the_same_day(self):
        self.set_shift(self.morning)
        self.punch(at(DAY, 7, 30))  # late for 06:00
        self.assertIn("late_come", self.marks()[0])
        self.set_shift(self.office)
        self.punch(at(DAY, 17, 30))  # 07:30 is early for 08:00
        marks, attendance = self.marks()
        self.assertNotIn("late_come", marks)
        self.assertEqual(attendance.shift_id, self.office)

    def test_widened_grace_time_removes_the_late_mark(self):
        from attendance.models import GraceTime

        grace = GraceTime.objects.create(
            allowed_time="00:05:00", allowed_time_in_secs=300, allowed_clock_in=True
        )
        self.office.grace_time_id = grace
        self.office.save()
        self.set_shift(self.office)
        self.punch(at(DAY, 8, 10))
        self.assertIn("late_come", self.marks()[0])
        GraceTime.objects.filter(pk=grace.pk).update(
            allowed_time="00:15:00", allowed_time_in_secs=900
        )
        self.punch(at(DAY, 17, 0))
        self.assertNotIn("late_come", self.marks()[0])

    def test_an_earlier_day_keeps_its_shift_unless_asked(self):
        past = DAY - timedelta(days=7)
        self.set_shift(self.morning)
        self.punch(at(past, 7, 30))  # late for the morning shift
        self.set_shift(self.office)
        self.punch(at(past, 15, 0))  # a late log for that past day
        marks, attendance = self.marks(past)
        self.assertEqual(attendance.shift_id, self.morning)
        self.assertIn("late_come", marks)

        result = logs.recompute_range(self.terminal, past, past, use_current_shift=True)
        self.assertEqual((result["days"], result["employees"]), (1, 1))
        marks, attendance = self.marks(past)
        self.assertEqual(attendance.shift_id, self.office)
        self.assertNotIn("late_come", marks)
        self.assertEqual(result["late"], 0)

    def test_recalculate_assigns_a_missing_shift_to_past_days(self):
        past = DAY - timedelta(days=3)
        self.punch(at(past, 9, 0))
        self.punch(at(past, 17, 0))
        self.assertEqual(self.marks(past)[0], [])
        self.set_shift(self.office)
        result = logs.recompute_range(self.terminal, past - timedelta(days=1), DAY)
        self.assertEqual(result["days"], 1)
        self.assertEqual(self.marks(past)[0], ["late_come"])
        self.assertEqual(result["late"], 1)
