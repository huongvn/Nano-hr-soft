"""
The FaceID terminal behind a gateway works like a 002 terminal
(specs/005-cgw-lift-gateway, T020).
"""

from datetime import datetime
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase
from django.utils import timezone

from biometric.cgw.connection import ChildConnection
from biometric.ebkn import codec, gateway, logs, sync  # noqa: F401 (hooks)
from biometric.models import BiometricEmployees, EbknLog, EbknTerminal, EbknUserSync
from horilla.testkit.factories import make_company, make_employee

from .access_fixtures import assign, make_level, make_schedule
from .cgw_fake import ScriptedCgw, ok_responder, settle
from .cgw_fixtures import FID_SERIAL, TOKEN, make_child_fid, make_gateway

DAY = datetime(2026, 11, 30, 8, 1)


def at(hh, mm):
    return timezone.make_aware(DAY.replace(hour=hh, minute=mm))


class ChildFidTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = make_company("CGW FID Ltd")
        cls.employee = make_employee(
            company=cls.company, email="an@cgw.test", first_name="An", last_name="Lê"
        )

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gw = gateway.Gateway()
        self.gateway = make_gateway(company=self.company)
        self.fid = make_child_fid(self.gateway)
        self.mapping = BiometricEmployees.objects.create(
            device_id=self.fid.device, user_id="1001", employee_id=self.employee
        )
        EbknUserSync.objects.all().delete()

    def online(self, responder=None):
        cgw = ScriptedCgw(self.gw, responder=responder)
        cgw.login(TOKEN)
        cgw.child_status(FID_SERIAL, "F500")
        return cgw

    def punch(self, cgw, log_id, moment, trans=True, name="TimeLog_v2"):
        cgw.event(
            name,
            serial=FID_SERIAL,
            trans=trans,
            LogID=log_id,
            UserID="1001",
            Time=codec.format_device_time(moment),
            AttendStat="DutyOn",
            Action="FACE",
        )

    def test_an_approved_online_child_is_bound_like_a_terminal(self):
        cgw = self.online()
        conn = self.gw.by_terminal[self.fid.pk]
        self.assertIsInstance(conn, ChildConnection)
        self.assertTrue(conn.trusted)
        self.assertTrue(EbknTerminal.objects.get(pk=self.fid.pk).connected)
        # Login hooks ran through the gateway: the clock was read.
        self.assertTrue(cgw.requests("GetTime", serial=FID_SERIAL))

    def test_a_pending_or_offline_child_is_not_bound(self):
        EbknTerminal.objects.filter(pk=self.fid.pk).update(state="pending")
        cgw = self.online()
        self.assertNotIn(self.fid.pk, self.gw.by_terminal)
        cgw.child_status(
            FID_SERIAL, "F500", online="0", last_seen="2026-12-07 11:00:00"
        )
        self.assertNotIn(self.fid.pk, self.gw.by_terminal)

    def test_sync_requests_carry_the_child_serial(self):
        cgw = self.online()
        sync.mark_dirty(self.fid, "1001", self.employee)

        async def go():
            await sync.drain(self.gw, self.fid.pk)
            await settle(self.gw)

        async_to_sync(go)()
        sent = cgw.requests("SetUserData", serial=FID_SERIAL)
        self.assertTrue(sent)
        self.assertEqual(sent[-1].fields["UserID"], "1001")
        self.assertFalse(EbknUserSync.objects.exists())

    def test_recognitions_are_stored_acked_and_counted_once(self):
        cgw = self.online()
        self.punch(cgw, "18", at(8, 1), trans=7)
        self.punch(cgw, "18", at(8, 1), trans=7)  # resent
        acks = cgw.responses("TimeLog_v2", serial=FID_SERIAL)
        self.assertEqual(
            [(a.fields["TransID"], a.fields["Result"]) for a in acks],
            [("7", "OK"), ("7", "OK")],
        )
        self.assertEqual(
            EbknLog.objects.filter(terminal=self.fid, log_id="18").count(), 1
        )

    def test_old_timelog_without_trans_id_is_acked_without_it(self):
        cgw = self.online()
        self.punch(cgw, "19", at(8, 5), trans=False, name="TimeLog")
        ack = cgw.responses("TimeLog", serial=FID_SERIAL)[-1]
        self.assertNotIn("TransID", ack.fields)
        self.assertEqual(ack.fields["Result"], "OK")

    def test_an_unapproved_child_gets_no_ack(self):
        EbknTerminal.objects.filter(pk=self.fid.pk).update(state="pending")
        cgw = self.online()
        self.punch(cgw, "20", at(8, 6))
        self.assertEqual(cgw.responses("TimeLog_v2"), [])
        self.assertFalse(EbknLog.objects.exists())

    def test_replayed_logs_keep_their_order(self):
        cgw = self.online()
        for n, minute in ((31, 1), (32, 2), (33, 3)):
            self.punch(cgw, str(n), at(9, minute))
        self.assertEqual(
            list(EbknLog.objects.order_by("pk").values_list("log_id", flat=True)),
            ["31", "32", "33"],
        )

    def test_a_child_offline_answer_keeps_the_change_queued(self):
        def responder(message):
            if message.name == "SetUserData":
                return {
                    "DeviceSerialNo": FID_SERIAL,
                    "Result": "Fail",
                    "Reason": "DeviceOffline",
                }
            return ok_responder(message)

        cgw = self.online(responder)
        sync.mark_dirty(self.fid, "1001", self.employee)

        async def go():
            await sync.drain(self.gw, self.fid.pk)
            await settle(self.gw)

        async_to_sync(go)()
        row = EbknUserSync.objects.get(user_id="1001")
        self.assertIn("Fail", row.last_error)
        self.assertTrue(cgw.requests("SetUserData"))

    def test_access_levels_reach_the_child(self):
        cgw = self.online()
        level = make_level(
            "Gate", make_schedule(company=self.company), [self.fid], self.company
        )
        assign(level, employee=self.employee)

        async def go():
            await sync.drain(self.gw, self.fid.pk)
            await settle(self.gw)

        async_to_sync(go)()
        zones = cgw.requests("SetAccessTimeZone", serial=FID_SERIAL)
        self.assertTrue(zones)
        user = cgw.requests("SetUserData", serial=FID_SERIAL)[-1]
        self.assertNotEqual(user.fields["TimeSet1"], "0")
