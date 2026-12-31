"""
Lift history (specs/005-cgw-lift-gateway, US4, T036): LiftOpen and LiftLog are
stored once, with names, and listed with filters.
"""

from datetime import datetime
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from biometric.cgw import connection, lift_sync  # noqa: F401 (hooks)
from biometric.ebkn import gateway
from biometric.models import LiftBoard, LiftEvent

from .access_fixtures import AccessWorld, enrol
from .cgw_fake import ScriptedCgw
from .cgw_fixtures import (
    FID_SERIAL,
    LIFT_SERIAL,
    TOKEN,
    make_board,
    make_child_fid,
    make_floors,
    make_gateway,
)


def lift_open_frame(trans, user_id, floors, result="OK", reason="", when=None):
    floors_xml = "".join(f"<FloorsOpened>{f}</FloorsOpened>" for f in floors)
    return (
        '<?xml version="1.0"?><Message><Event>LiftOpen</Event>'
        f"<DeviceSerialNo>{LIFT_SERIAL}</DeviceSerialNo><TerminalType>CLIFT</TerminalType>"
        f"<TransID>{trans}</TransID><Time>{when or '2026-12-07 15:22:34'}</Time>"
        f"<UserID>{user_id}</UserID><FidLogID>18</FidLogID><cardSN>{user_id}</cardSN>"
        f"<Trigger>wiegand</Trigger>{floors_xml}<Result>{result}</Result>"
        f"<Reason>{reason}</Reason><LatencyMs>420</LatencyMs></Message>"
    )


def lift_log_frame(trans, alarm=0, card="0", doors=(5,), when="2026-12-07 15:23:00"):
    bits = "".join("1" if d + 1 in doors else "0" for d in range(64))
    locks = "".join(
        f"<lockStatus><doorId>{d}</doorId><doorStatus>0</doorStatus></lockStatus>"
        for d in (1, 2)
    )
    return (
        '<?xml version="1.0"?><Message><Event>LiftLog</Event>'
        f"<DeviceSerialNo>{LIFT_SERIAL}</DeviceSerialNo><TransID>{trans}</TransID>"
        "<deviceKey>00000000000FF001</deviceKey><havLog>1</havLog>"
        f"<reqSeqNo>429496729594570132</reqSeqNo><cardSN>{card}</cardSN>"
        f"<passTime>{when}</passTime><logType>1</logType><operation>100</operation>"
        f"<alarmCode>{alarm}</alarmCode><passStatus>0</passStatus><readId>0</readId>"
        f"<deviceType>61</deviceType><doorIdInfo>{bits}</doorIdInfo>{locks}</Message>"
    )


class HistoryBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("lhs")
        cls.gateway = make_gateway(company=cls.w.company)
        cls.fid = make_child_fid(cls.gateway)
        cls.board = make_board(cls.gateway)
        cls.floors = make_floors(cls.board)

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        enrol(self.fid, self.w.lan, 1001)
        self.gw = gateway.Gateway()

    def online(self):
        cgw = ScriptedCgw(self.gw)
        cgw.login(TOKEN)
        cgw.child_status(FID_SERIAL, "F500")
        cgw.child_status(LIFT_SERIAL, "CLIFT")
        return cgw


class LiftEventTests(HistoryBase):
    def test_lift_open_is_stored_with_employee_floors_and_reason(self):
        cgw = self.online()
        cgw.frame(lift_open_frame(8, 1001, [5, 7], "Denied", "multiple_floors"))
        event = LiftEvent.objects.get(board=self.board, trans_id=8)
        self.assertEqual(event.kind, "open")
        self.assertEqual(event.employee, self.w.lan)
        self.assertEqual(event.floors, [5, 7])
        self.assertEqual(
            (event.trigger, event.result, event.reason),
            ("wiegand", "Denied", "multiple_floors"),
        )
        self.assertEqual(event.latency_ms, 420)
        self.assertEqual(
            timezone.localtime(event.time).replace(tzinfo=None),
            datetime(2026, 12, 7, 15, 22, 34),
        )
        ack = cgw.responses("LiftOpen", serial=LIFT_SERIAL)[-1]
        self.assertEqual((ack.get("TransID"), ack.get("Result")), ("8", "OK"))

    def test_lift_log_keeps_the_alarm_and_floors_from_door_bits(self):
        cgw = self.online()
        cgw.frame(lift_log_frame(9, alarm=83, doors=(5, 7)))
        event = LiftEvent.objects.get(board=self.board, trans_id=9)
        self.assertEqual(
            (event.kind, event.alarm_code, event.floors), ("log", 83, [5, 7])
        )
        self.assertIsNone(event.employee)
        self.assertEqual(len(event.raw["lockStatus"]), 2)
        self.assertEqual(cgw.responses("LiftLog")[-1].get("Result"), "OK")

    def test_a_duplicate_is_acknowledged_and_stored_once(self):
        cgw = self.online()
        cgw.frame(lift_open_frame(8, 1001, [5]))
        cgw.frame(lift_open_frame(8, 1001, [5]))
        self.assertEqual(LiftEvent.objects.filter(trans_id=8).count(), 1)
        self.assertEqual(len(cgw.responses("LiftOpen", serial=LIFT_SERIAL)), 2)

    def test_an_unapproved_board_gets_no_ack(self):
        LiftBoard.objects.entire().filter(pk=self.board.pk).update(state="pending")
        cgw = self.online()
        cgw.frame(lift_open_frame(8, 1001, [5]))
        self.assertFalse(LiftEvent.objects.exists())
        self.assertEqual(cgw.responses("LiftOpen"), [])


class HistoryViewTests(HistoryBase):
    def setUp(self):
        super().setUp()
        cgw = self.online()
        cgw.frame(lift_open_frame(1, 1001, [5], when="2026-12-05 09:00:00"))
        cgw.frame(lift_open_frame(2, 1001, [7], "Denied", "no_access"))
        cgw.frame(lift_log_frame(3, alarm=80))
        self.client.force_login(self.w.viewer)

    def get(self, **params):
        return self.client.get(
            reverse("cgw-board-history", args=[self.board.pk]), params
        )

    def test_shows_names_readable_reasons_and_alarms(self):
        response = self.get()
        self.assertContains(response, self.w.lan.get_full_name())
        self.assertContains(response, "Floor 4")
        self.assertContains(response, "No floor access")
        self.assertContains(response, "Unknown card or face")

    def test_filters_by_date_floor_result_and_employee(self):
        names = lambda r: sorted(e.trans_id for e in r.context["page"])  # noqa: E731
        self.assertEqual(names(self.get(date_from="2026-12-06")), [2, 3])
        self.assertEqual(names(self.get(date_to="2026-12-05")), [1])
        floor6 = self.floors[7]
        self.assertEqual(names(self.get(floor=floor6.pk)), [2])
        self.assertEqual(names(self.get(result="Denied")), [2])
        self.assertEqual(names(self.get(result="alarm")), [3])
        self.assertEqual(names(self.get(employee=self.w.lan.pk)), [1, 2])

    def test_needs_the_view_permission(self):
        self.client.force_login(self.w.nobody)
        response = self.get()
        self.assertIn(response.status_code, (302, 403))
        self.assertNotContains(
            response, "No floor access", status_code=response.status_code
        )
