"""Recognition snapshots: store, show, protect, expire (specs/002-ebkn-faceid, T033)."""

import base64
import io
import os
import shutil
import tempfile
from datetime import datetime, time, timedelta
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from attendance.models import AttendanceActivity
from base.models import (
    BiometricAttendance,
    EmployeeShift,
    EmployeeShiftDay,
    EmployeeShiftSchedule,
)
from biometric.ebkn import codec, gateway
from biometric.models import BiometricEmployees, EbknLog
from biometric.scheduler import trim_ebkn_snapshots
from employee.models import EmployeeWorkInformation
from horilla.testkit.factories import make_company, make_employee, make_user

from .ebkn_fixtures import make_terminal
from .test_ebkn_logs import FakeSocket

MEDIA = tempfile.mkdtemp(prefix="fhui-ebkn-media-")
DAY = datetime(2026, 11, 30).date()


def jpeg_b64(fmt="JPEG"):
    buffer = io.BytesIO()
    Image.new("RGB", (120, 160), (90, 120, 150)).save(buffer, fmt)
    return base64.b64encode(buffer.getvalue()).decode()


def at(hh, mm=0, day=DAY):
    return timezone.make_aware(datetime.combine(day, time(hh, mm)))


@override_settings(MEDIA_ROOT=MEDIA, TIME_ZONE="Asia/Ho_Chi_Minh")
class SnapshotTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        company = make_company("Snap Ltd")
        for c in (None, company):
            BiometricAttendance.objects.update_or_create(
                company_id=c, defaults={"is_installed": True}
            )
        shift = EmployeeShift.objects.create(employee_shift="Day")
        shift.company_id.add(company)
        for day in EmployeeShiftDay.objects.all():
            EmployeeShiftSchedule.objects.create(
                shift_id=shift,
                day=day,
                start_time=time(8),
                end_time=time(17),
                minimum_working_hour="08:00",
            )
        cls.manager_user = make_user("snapmgr")
        cls.manager = make_employee(
            company=company, email="m@snap.test", user=cls.manager_user
        )
        cls.subject_user = make_user("snapsubject")
        cls.subject = make_employee(
            company=company, email="s@snap.test", user=cls.subject_user, shift=shift
        )
        EmployeeWorkInformation.objects.filter(employee_id=cls.subject).update(
            reporting_manager_id=cls.manager
        )
        cls.colleague = make_user("snapcolleague")
        make_employee(company=company, email="c@snap.test", user=cls.colleague)
        cls.hr = make_user("snaphr")
        make_employee(company=company, email="hr@snap.test", user=cls.hr)
        cls.hr.user_permissions.add(Permission.objects.get(codename="view_attendance"))
        cls.log_viewer = make_user("snaplogviewer")
        make_employee(company=company, email="lv@snap.test", user=cls.log_viewer)
        cls.log_viewer.user_permissions.add(
            Permission.objects.get(codename="view_ebknlog")
        )

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.terminal = make_terminal("SNAP-1", state="approved")
        BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="1001", employee_id=self.subject
        )
        self.gw = gateway.Gateway()
        self.ws = FakeSocket()
        self.conn = gateway.Connection(
            ws=self.ws, terminal_id=self.terminal.pk, serial="SNAP-1", trusted=True
        )

    def punch(self, moment, image=None, photo="Yes", log_id="1", stat="Duty On"):
        fields = {
            "LogID": log_id,
            "UserID": "1001",
            "Time": codec.format_device_time(moment),
            "AttendStat": stat,
            "Photo": photo,
        }
        if image is not None:
            fields["LogImage"] = image
        async_to_sync(self.gw.handle_frame)(
            self.conn, codec.build_event("TimeLog_v2", **fields)
        )
        return self.ws.sent[-1]

    def test_snapshot_is_decoded_and_saved(self):
        ack = self.punch(at(8, 1), jpeg_b64())
        self.assertEqual(ack.get("Result"), "OK")
        log = EbknLog.objects.get()
        self.assertTrue(log.snapshot.name.startswith("biometric/ebknlog/snapshot/"))
        self.assertTrue(os.path.exists(log.snapshot.path))
        self.assertTrue(log.applied)

    def test_corrupt_or_non_jpeg_keeps_the_log_without_snapshot(self):
        with self.assertLogs("biometric.ebkn.logs", "WARNING"):
            self.punch(at(8, 1), "%%% not base64 %%%", log_id="1")
        with self.assertLogs("biometric.ebkn.logs", "WARNING"):
            self.punch(at(9, 1), jpeg_b64("PNG"), log_id="2")
        self.assertEqual(EbknLog.objects.count(), 2)
        self.assertFalse(EbknLog.objects.exclude(snapshot="").exists())

    def test_photo_no_means_no_snapshot(self):
        self.punch(at(8, 1), jpeg_b64(), photo="No")
        self.assertFalse(EbknLog.objects.get().snapshot)

    def test_repeat_delivery_does_not_store_a_second_file(self):
        self.punch(at(8, 1), jpeg_b64())
        self.punch(at(8, 1), jpeg_b64())
        folder = os.path.dirname(EbknLog.objects.get().snapshot.path)
        self.assertEqual(len(os.listdir(folder)), 1)

    def media(self, user):
        self.client.force_login(user)
        return self.client.get("/media/" + EbknLog.objects.get().snapshot.name)

    def test_snapshot_access(self):
        self.punch(at(8, 1), jpeg_b64())
        self.assertEqual(self.media(self.subject_user).status_code, 200)
        self.assertEqual(self.media(self.manager_user).status_code, 200)
        self.assertEqual(self.media(self.hr).status_code, 200)
        self.assertEqual(self.media(self.colleague).status_code, 404)
        self.assertEqual(self.media(self.log_viewer).status_code, 404)

    def test_snapshot_is_shown_on_the_attendance_activity(self):
        self.punch(at(8, 1), jpeg_b64())
        activity = AttendanceActivity.objects.get(employee_id=self.subject)
        self.assertIn(
            EbknLog.objects.get().snapshot.url, activity.ebkn_snapshots_html()
        )
        self.client.force_login(self.hr)
        hr_perm = Permission.objects.get(codename="view_attendanceactivity")
        self.hr.user_permissions.add(hr_perm)
        page = self.client.get(
            reverse("attendance-activity-single-view", args=[activity.pk]),
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(page, "Recognition snapshot")
        self.assertContains(page, EbknLog.objects.get().snapshot.url)

    @override_settings(HORILLA_EBKN_SNAPSHOT_DAYS=90)
    def test_retention_deletes_old_files_and_keeps_logs_and_attendance(self):
        old = timezone.now() - timedelta(days=120)
        self.punch(old, jpeg_b64(), log_id="1")
        self.punch(at(8, 1, day=timezone.localdate()), jpeg_b64(), log_id="2")
        old_log = EbknLog.objects.get(log_id="1")
        old_path = old_log.snapshot.path
        activities = AttendanceActivity.objects.count()

        self.assertEqual(trim_ebkn_snapshots(), 1)
        old_log.refresh_from_db()
        self.assertFalse(old_log.snapshot)
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(EbknLog.objects.get(log_id="2").snapshot)
        self.assertEqual(EbknLog.objects.count(), 2)
        self.assertEqual(AttendanceActivity.objects.count(), activities)
        self.assertEqual(trim_ebkn_snapshots(), 0)
