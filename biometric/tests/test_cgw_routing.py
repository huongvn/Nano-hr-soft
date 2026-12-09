"""Children, control events and routing (specs/005-cgw-lift-gateway, T009)."""

from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase

from biometric.ebkn import gateway
from biometric.models import (
    BiometricDevices,
    CgwGateway,
    EbknTerminal,
    GwAlert,
    LiftBoard,
)
from horilla.testkit.factories import make_company

from .cgw_fake import ScriptedCgw
from .cgw_fixtures import FID_SERIAL, LIFT_SERIAL, TOKEN, make_gateway


class CgwRoutingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = make_company("CGW Routing Ltd")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gw = gateway.Gateway()
        self.gateway = make_gateway(company=self.company)
        self.cgw = ScriptedCgw(self.gw)
        self.cgw.login(TOKEN)

    def test_child_status_creates_pending_children(self):
        self.cgw.child_status(FID_SERIAL, "F500")
        self.cgw.child_status(LIFT_SERIAL, "CLIFT")
        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        self.assertEqual((fid.state, fid.gateway_id), ("pending", self.gateway.pk))
        self.assertTrue(fid.online_via_gateway)
        device = BiometricDevices.objects.get(pk=fid.device_id)
        self.assertEqual(
            (device.machine_type, device.company_id_id), ("ebkn", self.company.pk)
        )
        board = LiftBoard.objects.get(serial=LIFT_SERIAL)
        self.assertEqual(
            (board.state, board.gateway_id, board.device_key),
            ("pending", self.gateway.pk, "00000000000FF001"),
        )

    def test_control_events_are_acked_while_children_wait(self):
        self.cgw.child_status(FID_SERIAL, "F500")
        self.cgw.event(
            "GwStatus",
            Time="2026-12-07 10:00:00",
            Firmware="0.1.0",
            LiftMode="direct",
            QueuePending="3",
        )
        self.cgw.event(
            "GwAlert", Time="2026-12-07 10:00:01", Code="FidOffline", Detail="60 s"
        )
        acks = [
            (
                m.name,
                m.fields.get("DeviceSerialNo"),
                m.fields.get("TransID"),
                m.fields.get("Result"),
            )
            for m in self.cgw.responses()
            if m.name in ("ChildStatus", "GwStatus", "GwAlert")
        ]
        self.assertEqual(
            acks,
            [
                ("ChildStatus", FID_SERIAL, "1", "OK"),
                ("GwStatus", self.cgw.serial, "2", "OK"),
                ("GwAlert", self.cgw.serial, "3", "OK"),
            ],
        )
        gw = CgwGateway.objects.get(pk=self.gateway.pk)
        self.assertEqual(
            (gw.firmware, gw.lift_mode, gw.status["QueuePending"]),
            ("0.1.0", "direct", "3"),
        )
        self.assertTrue(GwAlert.objects.filter(code="FidOffline").exists())

    def test_a_duplicate_alert_is_acked_and_stored_once(self):
        self.cgw.event(
            "GwAlert", trans=9, Time="2026-12-07 10:00:01", Code="QueueNearFull"
        )
        self.cgw.event(
            "GwAlert", trans=9, Time="2026-12-07 10:00:01", Code="QueueNearFull"
        )
        self.assertEqual(len(self.cgw.responses("GwAlert")), 2)
        self.assertEqual(GwAlert.objects.count(), 1)

    def test_an_older_report_does_not_overwrite(self):
        self.cgw.child_status(
            FID_SERIAL,
            "F500",
            online="1",
            last_seen="2026-12-07 10:05:00",
            firmware="2.0",
        )
        self.cgw.child_status(
            FID_SERIAL,
            "F500",
            online="0",
            last_seen="2026-12-07 10:00:00",
            firmware="1.0",
        )
        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        self.assertTrue(fid.online_via_gateway)
        self.assertEqual(fid.child_firmware, "2.0")

    def test_a_device_moving_gateways_keeps_its_state(self):
        self.cgw.child_status(FID_SERIAL, "F500")
        EbknTerminal.objects.filter(serial_no=FID_SERIAL).update(state="approved")
        other = make_gateway(serial="CGW-00000000F002", company=self.company)
        cgw2 = ScriptedCgw(self.gw, serial=other.serial)
        cgw2.login(TOKEN)
        cgw2.child_status(FID_SERIAL, "F500", last_seen="2026-12-07 11:00:00")
        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        self.assertEqual((fid.gateway_id, fid.state), (other.pk, "approved"))

    def test_data_from_an_unknown_device_is_not_acked(self):
        self.cgw.event(
            "TimeLog_v2",
            serial="UNKNOWN-1",
            LogID="1",
            UserID="5",
            Time="2026-12-7-T10:00:00Z",
        )
        self.assertEqual(self.cgw.responses("TimeLog_v2"), [])

    def test_an_unapproved_gateway_gets_no_acks(self):
        CgwGateway.objects.filter(pk=self.gateway.pk).update(state="pending")
        cgw = ScriptedCgw(self.gw)
        cgw.login(TOKEN)
        cgw.child_status(FID_SERIAL, "F500")
        self.assertEqual(cgw.responses("ChildStatus"), [])
        self.assertFalse(EbknTerminal.objects.filter(serial_no=FID_SERIAL).exists())

    def test_a_child_report_stores_its_reason(self):
        self.cgw.event(
            "ChildStatus",
            serial=FID_SERIAL,
            TerminalType="F500",
            Firmware="1.0",
            Online="0",
            LastSeen="2026-12-07 10:00:00",
            Reason="timeout",
        )
        self.cgw.event(
            "ChildStatus",
            serial=LIFT_SERIAL,
            TerminalType="CLIFT",
            Firmware="2023010601",
            Online="0",
            LastSeen="2026-12-07 10:00:00",
            Reason="disconnected",
        )
        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        board = LiftBoard.objects.get(serial=LIFT_SERIAL)
        self.assertEqual(fid.state_reason, "timeout")
        self.assertEqual(board.state_reason, "disconnected")
        self.cgw.child_status(FID_SERIAL, "F500", online="1")
        fid.refresh_from_db()
        self.assertEqual(fid.state_reason, "")

    def test_a_response_without_a_serial_reaches_the_open_request(self):
        """Contract §2.2: with no DeviceSerialNo, the name decides."""
        from biometric.cgw import liftxml
        from biometric.ebkn import codec

        self.cgw.child_status(FID_SERIAL, "F500")
        self.cgw.child_status(LIFT_SERIAL, "CLIFT")
        EbknTerminal.objects.filter(serial_no=FID_SERIAL).update(state="approved")
        LiftBoard.objects.filter(serial=LIFT_SERIAL).update(state="approved")
        self.cgw.child_status(FID_SERIAL, "F500")
        self.cgw.child_status(LIFT_SERIAL, "CLIFT")

        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        board = LiftBoard.objects.get(serial=LIFT_SERIAL)
        self.cgw.responder = lambda message: {
            "Result": "OK",
            "Time": "2026-12-7-T10:00:00Z",
            "GwResult": "OK",
            "result": "true",
            "data": "{}",
            "IP": "10.0.0.5",
        }

        async def ask():
            child = await self.gw.request(fid.pk, "GetTime")
            lift = await self.gw.request_on(
                self.gw.by_board[board.pk],
                "getDeviceInfo",
                liftxml.build("getDeviceInfo", {}, board.serial),
            )
            gw_conn = self.gw.by_gateway[self.gateway.pk]
            gateway_reply = await self.gw.request_on(
                gw_conn, "GetGwStatus", codec.build_request("GetGwStatus")
            )
            return child, lift, gateway_reply

        child, lift, gateway_reply = async_to_sync(ask)()
        self.assertEqual(child.fields["Time"], "2026-12-7-T10:00:00Z")
        self.assertEqual(lift.fields["data"], "{}")
        self.assertEqual(gateway_reply.fields["IP"], "10.0.0.5")
