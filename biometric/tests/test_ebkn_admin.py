"""Terminal management screens and actions (specs/002-ebkn-faceid, T011/T017/T022)."""

from datetime import datetime, time
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from base.models import BiometricAttendance
from biometric.ebkn import codec, logs
from biometric.models import (
    BiometricDevices,
    BiometricEmployees,
    EbknCommand,
    EbknLog,
    EbknTerminal,
    EbknUnknownAttempt,
)
from horilla.testkit.factories import make_company, make_employee, make_user

from .ebkn_fixtures import make_terminal

HX = {"HTTP_HX_REQUEST": "true"}


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class EbknAdminTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = make_company("EBKN Admin Ltd")
        cls.admin = make_user("ebknadmin", is_superuser=True)
        make_employee(company=cls.company, email="admin@ebkn.test", user=cls.admin)
        cls.viewer = make_user("ebknviewer")
        make_employee(company=cls.company, email="viewer@ebkn.test", user=cls.viewer)
        cls.viewer.user_permissions.add(
            Permission.objects.get(codename="view_biometricdevices")
        )
        cls.worker = make_employee(
            company=cls.company, email="worker@ebkn.test", first_name="Worker"
        )
        # The biometric screens are behind Settings > Biometric attendance.
        for company in (None, cls.company):
            BiometricAttendance.objects.update_or_create(
                company_id=company, defaults={"is_installed": True}
            )

    def setUp(self):
        self.terminal = make_terminal("GATE-1")
        self.device = self.terminal.device
        wake = patch("biometric.ebkn_views.wake")
        self.wake = wake.start()
        self.addCleanup(wake.stop)
        queue_wake = patch("biometric.ebkn.wake.wake")
        queue_wake.start()
        self.addCleanup(queue_wake.stop)

    def login(self, user):
        self.client.force_login(user)


class DeviceFormTests(EbknAdminTestBase):
    def post_device(self, **data):
        payload = {
            "name": "Front door",
            "machine_type": "ebkn",
            "device_direction": "system",
            "ebkn_serial_no": "F500-0009",
            "company_id": self.company.pk,
        }
        payload.update(data)
        self.login(self.admin)
        return self.client.post(reverse("biometric-device-add"), payload, **HX)

    def test_adding_an_ebkn_device_creates_its_terminal(self):
        EbknUnknownAttempt.objects.create(serial_no="F500-0009")
        self.post_device(machine_ip="10.1.1.1", port="4370")
        terminal = EbknTerminal.objects.get(serial_no="F500-0009")
        self.assertEqual(terminal.state, EbknTerminal.STATE_PENDING)
        self.assertEqual(terminal.device.name, "Front door")
        self.assertEqual(terminal.device.machine_ip, "")
        self.assertIsNone(terminal.device.port)
        self.assertFalse(EbknUnknownAttempt.objects.exists())

    def test_serial_is_required_valid_and_unique(self):
        for serial in ("", "bad serial", "GATE-1"):
            self.post_device(ebkn_serial_no=serial)
            self.assertFalse(
                BiometricDevices.objects.filter(name="Front door").exists(), serial
            )

    def test_add_form_is_prefilled_from_unknown_terminal(self):
        self.login(self.admin)
        response = self.client.get(
            reverse("biometric-device-add") + "?ebkn_serial=NEW-7", **HX
        )
        self.assertContains(response, 'value="NEW-7"')


class StateActionTests(EbknAdminTestBase):
    def act(self, action, user=None, method="post"):
        self.login(user or self.admin)
        url = reverse("ebkn-set-state", args=[self.device.pk, action])
        return getattr(self.client, method)(url, **HX)

    def test_approve_block_unblock(self):
        self.assertEqual(self.act("approve").status_code, 204)
        self.terminal.refresh_from_db()
        self.assertEqual(self.terminal.state, "approved")
        self.act("block")
        self.terminal.refresh_from_db()
        self.assertEqual(self.terminal.state, "blocked")
        self.act("unblock")
        self.terminal.refresh_from_db()
        self.assertEqual(self.terminal.state, "pending")
        self.assertEqual(self.wake.call_count, 3)

    def test_each_action_leaves_an_audit_row(self):
        self.act("approve")
        self.act("block")
        rows = list(
            EbknCommand.objects.filter(terminal=self.terminal)
            .order_by("created_at")
            .values_list("kind", "requested_by", "status")
        )
        self.assertEqual(
            rows, [("approve", self.admin.pk, "done"), ("block", self.admin.pk, "done")]
        )

    def test_get_is_refused(self):
        self.assertEqual(self.act("approve", method="get").status_code, 405)
        self.terminal.refresh_from_db()
        self.assertEqual(self.terminal.state, "pending")

    def test_view_permission_is_not_enough(self):
        self.act("approve", user=self.viewer)
        self.terminal.refresh_from_db()
        self.assertEqual(self.terminal.state, "pending")
        self.assertFalse(EbknCommand.objects.exists())

    def test_unknown_action_is_404(self):
        self.assertEqual(self.act("explode").status_code, 404)


class CommandScreenTests(EbknAdminTestBase):
    def test_sync_time_queues_a_command_and_shows_its_status(self):
        self.login(self.admin)
        response = self.client.post(
            reverse("ebkn-sync-time", args=[self.device.pk]), **HX
        )
        command = EbknCommand.objects.get(kind="sync_time")
        self.assertEqual((command.status, command.requested_by), ("queued", self.admin))
        self.assertContains(response, reverse("ebkn-command-status", args=[command.pk]))

    def test_fetch_logs_form_validates_the_range(self):
        self.login(self.admin)
        url = reverse("ebkn-fetch-logs", args=[self.device.pk])
        self.assertContains(self.client.get(url, **HX), 'type="date"')
        self.client.post(url, {"begin": "2026-11-30", "end": "2026-11-01"}, **HX)
        self.assertFalse(EbknCommand.objects.exists())
        self.client.post(url, {"begin": "2026-11-01", "end": "2026-11-30"}, **HX)
        command = EbknCommand.objects.get(kind="fetch_logs")
        self.assertEqual(command.args, {"begin": "2026-11-01", "end": "2026-11-30"})

    def test_generic_fetch_logs_action_opens_the_ebkn_form(self):
        self.login(self.admin)
        response = self.client.get(
            reverse("biometric-device-fetch-logs", args=[self.device.pk]), **HX
        )
        self.assertContains(response, reverse("ebkn-fetch-logs", args=[self.device.pk]))

    def test_finished_command_stops_polling(self):
        command = EbknCommand.objects.create(
            terminal=self.terminal,
            kind="fetch_logs",
            status="done",
            result={"new": 3, "known": 5, "skipped": 0},
        )
        self.login(self.viewer)
        response = self.client.get(
            reverse("ebkn-command-status", args=[command.pk]), **HX
        )
        self.assertContains(response, "3 new log(s)")
        self.assertNotContains(response, "hx-trigger")


class CardTests(EbknAdminTestBase):
    def test_card_shows_status_clock_and_queue(self):
        now = timezone.now()
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(
            state="approved",
            connected=True,
            last_seen=now,
            last_ip="10.0.0.5",
            device_clock=now + timezone.timedelta(minutes=6),
            clock_checked_at=now,
        )
        self.login(self.admin)
        html = self.client.get(reverse("biometric-card-view"), **HX).content.decode()
        self.assertIn("GATE-1", html)
        self.assertIn("Online", html)
        self.assertIn("10.0.0.5", html)
        self.assertIn("+360s", html)
        self.assertIn("more than 5 minutes off", html)
        self.assertIn("Changes waiting", html)

    def test_poll_job_skips_ebkn_devices(self):
        from biometric import views

        BiometricDevices.objects.filter(pk=self.device.pk).update(
            is_scheduler=True, scheduler_duration="00:01"
        )
        with patch.dict(views._BIOMETRIC_SCHEDULERS, {"ebkn": lambda pk: 1 / 0}):
            views.poll_biometric_devices()  # would raise inside if not skipped


class UnknownAndUnmatchedTests(EbknAdminTestBase):
    def test_unknown_terminals_are_listed_with_add(self):
        EbknUnknownAttempt.objects.create(serial_no="NEW-7", last_ip="10.9.9.9")
        self.login(self.admin)
        response = self.client.get(reverse("ebkn-unknown-terminals"), **HX)
        self.assertContains(response, "NEW-7")
        self.assertContains(response, "?ebkn_serial=NEW-7")

    def test_mapping_an_unmatched_user_applies_their_logs(self):
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="approved")
        moment = timezone.make_aware(datetime.combine(datetime(2026, 11, 30), time(8)))
        logs.store_log(
            self.terminal.pk,
            {"LogID": "1", "UserID": "4004", "Time": codec.format_device_time(moment)},
        )
        self.login(self.admin)
        listing = self.client.get(reverse("ebkn-unmatched-logs"), **HX)
        self.assertContains(listing, "4004")
        with patch("biometric.ebkn.logs.apply_log", return_value=True) as apply:
            self.client.post(
                reverse("ebkn-map-user"),
                {
                    "terminal_id": self.terminal.pk,
                    "user_id": "4004",
                    "employee_id": self.worker.pk,
                },
                **HX,
            )
        self.assertTrue(
            BiometricEmployees.objects.filter(
                device_id=self.device, user_id="4004", employee_id=self.worker
            ).exists()
        )
        self.assertEqual(EbknLog.objects.get().employee_id, self.worker)
        apply.assert_called_once()

    def test_map_refuses_a_user_id_taken_by_someone_else(self):
        other = make_employee(company=self.company, email="other@ebkn.test")
        BiometricEmployees.objects.create(
            device_id=self.device, user_id="4004", employee_id=other
        )
        self.login(self.admin)
        self.client.post(
            reverse("ebkn-map-user"),
            {
                "terminal_id": self.terminal.pk,
                "user_id": "4004",
                "employee_id": self.worker.pk,
            },
            **HX,
        )
        self.assertEqual(
            BiometricEmployees.objects.get(device_id=self.device).employee_id, other
        )


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class TimeZoneScreenTests(EbknAdminTestBase):
    def url(self):
        return reverse("ebkn-time-zone", args=[self.device.pk])

    def test_get_reads_the_setting_and_post_sets_it(self):
        self.login(self.admin)
        self.client.get(self.url(), **HX)
        read = EbknCommand.objects.get(kind="read_setting")
        self.assertEqual(read.args, {"param": "NTPServer"})
        self.client.post(self.url(), **HX)
        self.assertTrue(EbknCommand.objects.filter(kind="set_time_zone").exists())

    def test_view_permission_cannot_change_it(self):
        self.login(self.viewer)
        self.client.post(self.url(), **HX)
        self.assertFalse(EbknCommand.objects.filter(kind="set_time_zone").exists())

    def test_panel_shows_mismatch_and_offers_the_fix(self):
        command = EbknCommand.objects.create(
            terminal=self.terminal,
            kind="read_setting",
            args={"param": "NTPServer"},
            status="done",
            result={
                "param": "NTPServer",
                "fields": {
                    "Value1": "1.cn.pool.ntp.org",
                    "Value2": "480",
                    "Value3": "60",
                },
            },
        )
        self.login(self.admin)
        page = self.client.get(reverse("ebkn-command-status", args=[command.pk]), **HX)
        self.assertContains(page, "UTC+08:00")
        self.assertContains(page, "UTC+07:00")
        self.assertContains(page, "1.cn.pool.ntp.org")
        self.assertContains(page, "Set the terminal to UTC+07:00")

    def test_panel_when_it_already_matches(self):
        command = EbknCommand.objects.create(
            terminal=self.terminal,
            kind="read_setting",
            args={"param": "NTPServer"},
            status="done",
            result={"param": "NTPServer", "fields": {"Value2": "420"}},
        )
        self.login(self.admin)
        page = self.client.get(reverse("ebkn-command-status", args=[command.pk]), **HX)
        self.assertContains(page, "uses the app's time zone")
        self.assertNotContains(page, "Set the terminal to")

    def test_done_change_is_reported(self):
        command = EbknCommand.objects.create(
            terminal=self.terminal,
            kind="set_time_zone",
            status="done",
            result={
                "before": "480",
                "after": "420",
                "set_to": "2026-12-2-T16:30:00Z",
                "drift_seconds": 0,
            },
        )
        self.login(self.admin)
        page = self.client.get(reverse("ebkn-command-status", args=[command.pk]), **HX)
        self.assertContains(page, "from UTC+08:00 to UTC+07:00")


class RecalculateScreenTests(EbknAdminTestBase):
    def test_refused_unless_first_last(self):
        self.login(self.admin)
        page = self.client.get(reverse("ebkn-recalculate", args=[self.device.pk]), **HX)
        self.assertContains(page, "First In / Last Out")
        self.assertNotContains(page, 'type="date"')

    def test_queues_without_blocking_and_the_scheduler_runs_it(self):
        from biometric.scheduler import run_ebkn_recalculations

        BiometricDevices.objects.filter(pk=self.device.pk).update(
            device_direction="first_last"
        )
        self.login(self.admin)
        url = reverse("ebkn-recalculate", args=[self.device.pk])
        self.assertContains(self.client.get(url, **HX), 'type="date"')
        with patch("biometric.ebkn.logs.recompute_range") as run:
            page = self.client.post(
                url,
                {"begin": "2026-11-01", "end": "2026-11-30", "use_current_shift": "on"},
                **HX,
            )
            run.assert_not_called()  # nothing heavy inside the web request
        self.assertContains(page, "Queued")
        row = EbknCommand.objects.get(kind="recalculate")
        self.assertEqual((row.status, row.requested_by), ("queued", self.admin))

        def fake(terminal, begin, end, use_current, progress=None):
            progress(0, 3)
            return {"days": 3, "employees": 2, "late": 1, "early": 0, "errors": 0}

        with patch("biometric.ebkn.logs.recompute_range", side_effect=fake) as run:
            run_ebkn_recalculations()
        self.assertTrue(run.call_args.args[3])
        row.refresh_from_db()
        self.assertEqual(row.status, "done")
        self.assertEqual(row.result["days"], 3)
        page = self.client.get(reverse("ebkn-command-status", args=[row.pk]), **HX)
        self.assertContains(page, "Recalculated 3 day(s) for 2 employee(s)")

    def test_failure_is_reported_and_stale_runs_expire(self):
        from biometric.scheduler import run_ebkn_recalculations

        failing = EbknCommand.objects.create(
            terminal=self.terminal,
            kind="recalculate",
            args={"begin": "2026-11-01", "end": "2026-11-02"},
        )
        stale = EbknCommand.objects.create(
            terminal=self.terminal, kind="recalculate", status="running", args={}
        )
        EbknCommand.objects.filter(pk=stale.pk).update(
            created_at=timezone.now() - timezone.timedelta(hours=3)
        )
        with patch(
            "biometric.ebkn.logs.recompute_range", side_effect=RuntimeError("boom")
        ):
            run_ebkn_recalculations()
        failing.refresh_from_db()
        stale.refresh_from_db()
        self.assertEqual((failing.status, failing.result["error"]), ("failed", "boom"))
        self.assertEqual(stale.status, "failed")

    def test_needs_attendance_permission(self):
        BiometricDevices.objects.filter(pk=self.device.pk).update(
            device_direction="first_last"
        )
        self.viewer.user_permissions.add(
            Permission.objects.get(codename="change_biometricdevices")
        )
        self.login(self.viewer)
        response = self.client.post(
            reverse("ebkn-recalculate", args=[self.device.pk]),
            {"begin": "2026-11-01", "end": "2026-11-02"},
            **HX,
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(EbknCommand.objects.filter(kind="recalculate").exists())
