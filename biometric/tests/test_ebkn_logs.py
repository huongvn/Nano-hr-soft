"""Recognitions become attendance (specs/002-ebkn-faceid, T018/T019)."""

from datetime import datetime, time
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase, override_settings
from django.utils import timezone

from attendance.models import AttendanceActivity
from base.models import EmployeeShift, EmployeeShiftDay, EmployeeShiftSchedule
from biometric.ebkn import codec, gateway, logs
from biometric.models import BiometricEmployees, EbknLog
from horilla.testkit.factories import make_company, make_employee

from .ebkn_fixtures import make_terminal


class FakeSocket:
    def __init__(self):
        self.sent = []
        self.closed = False
        self.on_send = None

    async def send(self, text):
        if self.on_send:
            self.on_send(text)
        self.sent.append(codec.parse(text))

    async def close(self):
        self.closed = True


def local(day, hh, mm, ss=0):
    return timezone.make_aware(
        datetime.combine(day, time(hh, mm, ss)), timezone.get_default_timezone()
    )


DAY = datetime(2026, 11, 30).date()  # a Monday in the past


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class EbknLogTestBase(TestCase):
    direction = "system"

    @classmethod
    def setUpTestData(cls):
        company = make_company("EBKN Ltd")
        shift = EmployeeShift.objects.create(employee_shift="Day")
        shift.company_id.add(company)
        for day in EmployeeShiftDay.objects.all():
            EmployeeShiftSchedule.objects.create(
                shift_id=shift,
                day=day,
                start_time=time(8, 0),
                end_time=time(17, 0),
                minimum_working_hour="08:00",
            )
        cls.employee = make_employee(
            company=company, email="an@ebkn.test", first_name="An", shift=shift
        )

    def setUp(self):
        self.terminal = make_terminal(
            "GATE-1", state="approved", device_direction=self.direction
        )
        BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="1001", employee_id=self.employee
        )
        self.gw = gateway.Gateway()
        self.ws = FakeSocket()
        self.conn = gateway.Connection(
            ws=self.ws, terminal_id=self.terminal.pk, serial="GATE-1", trusted=True
        )
        self.gw.by_terminal[self.terminal.pk] = self.conn

    def punch(
        self, moment, user="1001", log_id="", stat="Duty On", action="FACE", trans="7"
    ):
        fields = {
            "DeviceSerialNo": "GATE-1",
            "UserID": user,
            "Time": codec.format_device_time(moment),
            "AttendStat": stat,
            "Action": action,
            "TransID": trans,
        }
        if log_id:
            fields["LogID"] = log_id
        async_to_sync(self.gw.handle_frame)(
            self.conn, codec.build_event("TimeLog_v2", **fields)
        )
        return self.ws.sent[-1] if self.ws.sent else None

    def activities(self):
        return AttendanceActivity.objects.filter(employee_id=self.employee)


class StoreAckApplyTests(EbknLogTestBase):
    def test_log_is_stored_before_the_ack(self):
        order = []
        real_store = logs.store_log

        def recording_store(*args, **kwargs):
            result = real_store(*args, **kwargs)
            order.append("stored")
            return result

        self.ws.on_send = lambda _text: order.append("ack")
        with patch.object(logs, "store_log", side_effect=recording_store):
            ack = self.punch(local(DAY, 8, 1), log_id="1")
        self.assertEqual(order, ["stored", "ack"])
        self.assertEqual(EbknLog.objects.count(), 1)
        self.assertEqual((ack.kind, ack.name), ("Response", "TimeLog_v2"))
        self.assertEqual((ack.get("TransID"), ack.get("Result")), ("7", "OK"))

    def test_mapped_user_becomes_a_check_in(self):
        self.punch(local(DAY, 8, 1), log_id="1")
        log = EbknLog.objects.get()
        self.assertEqual(log.employee_id, self.employee)
        self.assertTrue(log.applied, log.apply_error)
        activity = self.activities().get()
        self.assertEqual(activity.in_datetime, local(DAY, 8, 1))
        self.assertIsNone(activity.clock_out)

    def test_then_duty_off_is_a_check_out(self):
        self.punch(local(DAY, 8, 1), log_id="1")
        self.punch(local(DAY, 17, 5), log_id="2", stat="Duty Off")
        activity = self.activities().get()
        self.assertEqual(activity.out_datetime, local(DAY, 17, 5))

    def test_hundred_repeats_count_once(self):
        for _ in range(100):
            ack = self.punch(local(DAY, 8, 1), log_id="55")
            self.assertEqual(ack.get("Result"), "OK")
        self.assertEqual(EbknLog.objects.count(), 1)
        self.assertEqual(self.activities().count(), 1)

    def test_repeats_without_log_id_count_once(self):
        for _ in range(100):
            self.assertEqual(self.punch(local(DAY, 8, 1)).get("Result"), "OK")
        self.assertEqual(EbknLog.objects.count(), 1)
        self.assertEqual(self.activities().count(), 1)

    def test_unmapped_user_is_kept_as_unmatched(self):
        ack = self.punch(local(DAY, 8, 1), user="2002", log_id="9")
        self.assertEqual(ack.get("Result"), "OK")
        log = EbknLog.objects.get()
        self.assertIsNone(log.employee_id)
        self.assertFalse(log.applied)
        self.assertEqual(list(logs.unmatched_logs()), [log])
        self.assertFalse(AttendanceActivity.objects.exists())

    def test_storage_failure_acks_fail(self):
        with patch.object(logs, "store_log", side_effect=RuntimeError("db down")):
            ack = self.punch(local(DAY, 8, 1), log_id="1")
        self.assertEqual(ack.get("Result"), "Fail")
        self.assertFalse(EbknLog.objects.exists())

    def test_offline_backlog_stored_once_each_in_order(self):
        for index, minute in enumerate((1, 30, 59), start=1):
            self.punch(local(DAY, 8, minute), log_id=str(index), stat="")
        self.assertEqual(
            list(
                EbknLog.objects.order_by("punched_at").values_list("log_id", flat=True)
            ),
            ["1", "2", "3"],
        )
        # alternate fallback for an unknown status: in, out, in
        self.assertEqual(self.activities().count(), 2)

    def test_untrusted_socket_is_neither_stored_nor_acked(self):
        self.conn.trusted = False
        self.assertIsNone(self.punch(local(DAY, 8, 1), log_id="1"))
        self.assertFalse(EbknLog.objects.exists())

    def test_door_event_without_user_is_acked_not_stored(self):
        ack = self.punch(local(DAY, 8, 1), user="0", action="ProgOpen", log_id="3")
        self.assertEqual(ack.get("Result"), "OK")
        self.assertFalse(EbknLog.objects.exists())

    def test_failed_verification_is_stored_but_not_attendance(self):
        self.punch(local(DAY, 8, 1), log_id="4", action="VerifyFail")
        log = EbknLog.objects.get()
        self.assertFalse(log.applied)
        self.assertIn("VerifyFail", log.apply_error)
        self.assertFalse(self.activities().exists())


class DirectionTests(EbknLogTestBase):
    def direction_of(self, mode, stat):
        self.terminal.device.device_direction = mode
        log = EbknLog(
            terminal=self.terminal,
            user_id="1001",
            punched_at=local(DAY, 9, 0),
            attend_stat=stat,
            employee_id=self.employee,
        )
        return logs._direction(log, self.terminal.device)

    def test_fixed_directions(self):
        self.assertEqual(self.direction_of("in", "Duty Off"), "in")
        self.assertEqual(self.direction_of("out", "Duty On"), "out")

    def test_system_reads_attend_stat(self):
        for stat in ("Duty On", "Overtime On", "Go Out Off", "In", "dutyon"):
            self.assertEqual(self.direction_of("system", stat), "in", stat)
        for stat in ("Duty Off", "Overtime Off", "Go Out On", "Out"):
            self.assertEqual(self.direction_of("system", stat), "out", stat)

    def test_alternate_and_unknown_status_follow_open_activity(self):
        self.assertEqual(self.direction_of("alternate", "Duty Off"), "in")
        self.assertEqual(self.direction_of("system", "Something"), "in")
        self.punch(local(DAY, 8, 1), log_id="1")  # opens an activity
        self.assertEqual(self.direction_of("alternate", "Duty On"), "out")
        self.assertEqual(self.direction_of("system", ""), "out")


class InDirectionDeviceTests(EbknLogTestBase):
    direction = "in"

    def test_in_device_always_checks_in(self):
        self.punch(local(DAY, 8, 1), log_id="1", stat="Duty Off")
        activity = self.activities().get()
        self.assertEqual(activity.in_datetime, local(DAY, 8, 1))


class UnmatchedTests(EbknLogTestBase):
    def test_mapping_later_applies_the_users_logs_once(self):
        self.punch(local(DAY, 8, 1), user="3003", log_id="1")
        self.punch(local(DAY, 17, 0), user="3003", log_id="2", stat="Duty Off")
        BiometricEmployees.objects.filter(device_id=self.terminal.device).update(
            user_id="3003"
        )
        self.assertEqual(logs.reapply_for(self.terminal.pk, "3003"), 2)
        self.assertEqual(logs.reapply_for(self.terminal.pk, "3003"), 0)
        self.assertEqual(self.activities().count(), 1)
        self.assertFalse(logs.unmatched_logs().exists())
        self.assertEqual(
            set(EbknLog.objects.values_list("employee_id", flat=True)),
            {self.employee.pk},
        )

    def test_without_attendance_logs_are_stored_and_nothing_errors(self):
        with patch("biometric.ebkn.logs.apps.is_installed", return_value=False):
            ack = self.punch(local(DAY, 8, 1), log_id="1")
        self.assertEqual(ack.get("Result"), "OK")
        log = EbknLog.objects.get()
        self.assertFalse(log.applied)
        self.assertFalse(self.activities().exists())
