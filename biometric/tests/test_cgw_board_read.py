"""
Reading the lift board from the app (specs/005-cgw-lift-gateway, T055): the
"Refresh board info" and "Read entries" actions of contracts/ui.md.
"""

import json
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase
from django.urls import reverse

from biometric.cgw import commands, connection  # noqa: F401 (poll hooks)
from biometric.ebkn import gateway
from biometric.models import CgwCommand

from .access_fixtures import AccessWorld, assign, enrol, make_level, make_schedule
from .cgw_fake import ScriptedCgw, settle
from .cgw_fixtures import (
    FID_SERIAL,
    LIFT_SERIAL,
    TOKEN,
    make_board,
    make_child_fid,
    make_floors,
    make_gateway,
)

INFO = {
    "deviceKey": "DE6268C1E3316E21",
    "newLogCnt": 4,
    "regPowCnt": 2,
    "firmWareVer": "2023010601",
    "doorType": 64,
    "closeDelay": 5,
}
CONFIG = {
    "logSaveType": 1,
    "appFirstFloor": 1,
    "doorParam": [{"doorWorkWay": 0}],
}
COUNTS = {"newLogCnt": 4, "oldLogCnt": 10, "readPos": 1, "writePos": 10}

ENTRIES = [
    {
        "index": 1,
        "cardSN": 1001,
        "validStart": "2026-01-01 00:00:00",
        "validEnd": "2026-12-31 23:00:00",
        "password": "123456",
        "isSuper": 0,
        "times": 0,
        "doorPower": [{"doorId": 1}, {"doorId": 5}],
    },
    {
        "index": 2,
        "cardSN": 9999,
        "validStart": "2000-01-01 00:00:00",
        "validEnd": "2099-12-31 23:00:00",
        "password": "",
        "isSuper": 1,
        "times": 3,
        "doorPower": [{"doorId": 7}],
    },
]


def board_responder(entries=None, fail=None):
    """The board's answers; ``fail`` maps an API name to its Reason."""

    def answer(message):
        serial = message.fields.get("DeviceSerialNo", "")
        base = {"DeviceSerialNo": serial}
        if fail and message.name in fail:
            return {
                **base,
                "GwResult": "Fail",
                "result": "false",
                "message": "",
                "Reason": fail[message.name],
            }
        if message.name == "getUserPower":
            pages = entries or []
            index = int(message.fields.get("index") or 0)
            if index >= len(pages):
                return {
                    **base,
                    "GwResult": "OK",
                    "result": "true",
                    "message": "complete",
                    "data": "",
                }
            return {
                **base,
                "GwResult": "OK",
                "result": "true",
                "message": "",
                "data": json.dumps(pages[index]),
            }
        payload = {
            "getDeviceInfo": INFO,
            "getConfig": CONFIG,
            "getLogCount": COUNTS,
        }.get(message.name)
        return {
            **base,
            "GwResult": "OK",
            "result": "true",
            "message": "",
            "data": json.dumps(payload or {}),
        }

    return answer


class BoardReadBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("cgwbr")
        cls.gateway = make_gateway(company=cls.w.company)
        cls.fid = make_child_fid(cls.gateway)
        cls.board = make_board(cls.gateway)
        cls.floors = make_floors(cls.board)

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gw = gateway.Gateway()
        self.cgw = ScriptedCgw(self.gw, responder=board_responder())
        self.cgw.login(TOKEN)
        self.cgw.child_status(FID_SERIAL, "F500")
        self.cgw.child_status(LIFT_SERIAL, "CLIFT")
        self.client.force_login(self.w.manager)

    def drain(self):
        async def go():
            await commands.run_queued(self.gw)
            await settle(self.gw)

        async_to_sync(go)()

    def queue(self, kind):
        return commands.queue(self.gateway, kind, self.w.manager, board=self.board.pk)

    def refresh(self):
        return self.client.post(reverse("cgw-board-refresh", args=[self.board.pk]))

    def read_entries(self):
        return self.client.post(reverse("cgw-board-entries", args=[self.board.pk]))


class BoardReadViewTests(BoardReadBase):
    def test_the_board_page_offers_both_reads_to_managers_only(self):
        response = self.client.get(reverse("cgw-board", args=[self.board.pk]))
        self.assertContains(
            response, reverse("cgw-board-refresh", args=[self.board.pk])
        )
        self.assertContains(
            response, reverse("cgw-board-entries", args=[self.board.pk])
        )
        self.assertContains(response, "Refresh board info")
        self.assertContains(response, "Read entries")
        self.client.force_login(self.w.viewer)
        response = self.client.get(reverse("cgw-board", args=[self.board.pk]))
        self.assertNotContains(
            response, reverse("cgw-board-refresh", args=[self.board.pk])
        )

    def test_a_read_is_a_recorded_post(self):
        self.client.get(reverse("cgw-board-refresh", args=[self.board.pk]))
        self.assertFalse(CgwCommand.objects.exists())
        self.refresh()
        command = CgwCommand.objects.get()
        self.assertEqual(
            (command.kind, command.args["board"], command.requested_by),
            ("read_board", self.board.pk, self.w.manager),
        )

    def test_view_only_users_cannot_read(self):
        self.client.force_login(self.w.viewer)
        for call in (self.refresh, self.read_entries):
            response = call()
            self.assertIn(response.status_code, (302, 403))
        self.assertFalse(CgwCommand.objects.exists())


class BoardRefreshTests(BoardReadBase):
    def test_refresh_stores_the_three_answers(self):
        self.refresh()
        self.drain()
        self.board.refresh_from_db()
        self.assertEqual(
            self.board.board_info["getDeviceInfo"]["deviceKey"], INFO["deviceKey"]
        )
        self.assertEqual(
            self.board.board_info["getConfig"]["appFirstFloor"],
            CONFIG["appFirstFloor"],
        )
        self.assertEqual(
            self.board.board_info["getLogCount"]["newLogCnt"], COUNTS["newLogCnt"]
        )
        self.assertIsNotNone(self.board.board_info_at)
        self.assertEqual(
            [m.name for m in self.cgw.requests("getDeviceInfo")], ["getDeviceInfo"]
        )
        self.assertEqual(
            [m.name for m in self.cgw.requests("getLogCount")], ["getLogCount"]
        )
        self.assertEqual(CgwCommand.objects.get().status, "done")

    def test_the_page_shows_the_board_information(self):
        self.refresh()
        self.drain()
        response = self.client.get(reverse("cgw-board", args=[self.board.pk]))
        self.assertContains(response, INFO["deviceKey"])
        self.assertContains(response, INFO["firmWareVer"])
        self.assertContains(response, str(COUNTS["oldLogCnt"]))

    def test_a_refusal_keeps_the_gateways_reason(self):
        self.cgw.responder = board_responder(fail={"getConfig": "Timeout"})
        self.refresh()
        self.drain()
        command = CgwCommand.objects.get()
        self.assertEqual(command.status, "failed")
        self.assertEqual(command.result["Reason"], "Timeout")
        self.board.refresh_from_db()
        self.assertEqual(self.board.board_info, {})

    def test_an_offline_board_fails_clearly(self):
        self.gw.by_board.clear()
        self.refresh()
        self.drain()
        command = CgwCommand.objects.get()
        self.assertEqual(command.status, "failed")
        self.assertIn("board", command.result["error"].lower())


class BoardEntriesTests(BoardReadBase):
    def test_entries_page_from_zero_and_are_normalised(self):
        self.cgw.responder = board_responder(entries=ENTRIES)
        self.read_entries()
        self.drain()
        self.board.refresh_from_db()
        self.assertEqual(
            [entry["cardSN"] for entry in self.board.board_entries], ["1001", "9999"]
        )
        self.assertEqual(self.board.board_entries[0]["floors"], [1, 5])
        self.assertNotIn("password", self.board.board_entries[0])
        # Pages 0 and 1 hold entries; page 2 answers ``complete``.
        self.assertEqual(
            [int(m.fields["index"]) for m in self.cgw.requests("getUserPower")],
            [0, 1, 2],
        )
        self.assertIsNotNone(self.board.entries_at)

    def test_reads_never_send_a_write_command(self):
        self.cgw.responder = board_responder(entries=ENTRIES)
        self.refresh()
        self.drain()
        self.read_entries()
        self.drain()
        names = {m.name for m in self.cgw.requests(serial=LIFT_SERIAL)}
        self.assertLessEqual(
            names,
            {"getDeviceInfo", "getConfig", "getLogCount", "getUserPower"},
        )
        for forbidden in ("setUserPower", "setPassword", "setLogCallBack"):
            self.assertNotIn(forbidden, names)

    def test_the_page_compares_the_board_with_the_app(self):
        enrol(self.fid, self.w.lan, 1001)
        schedule = make_schedule(company=self.w.company)
        level = make_level("Lift A", schedule, [], self.w.company)
        level.floors.set([self.floors[1], self.floors[5]])
        assign(level, employee=self.w.lan)
        # Minh has floors in the app, but no entry on the board.
        enrol(self.fid, self.w.minh, 1002)
        level2 = make_level("Lift B", schedule, [], self.w.company)
        level2.floors.set([self.floors[7]])
        assign(level2, employee=self.w.minh)
        board_rows = [
            {
                "index": 1,
                "cardSN": 1001,
                "validStart": "2026-01-01 00:00:00",
                "validEnd": "2026-12-31 23:00:00",
                "doorPower": [{"doorId": 1}, {"doorId": 5}],
            },
            {
                "index": 2,
                "cardSN": 9999,
                "validStart": "2000-01-01 00:00:00",
                "validEnd": "2099-12-31 23:00:00",
                "doorPower": [{"doorId": 7}],
            },
        ]
        self.cgw.responder = board_responder(entries=board_rows)
        self.read_entries()
        self.drain()
        response = self.client.get(reverse("cgw-board", args=[self.board.pk]))
        self.assertContains(response, "Matches the app")
        self.assertContains(response, "Not in the app")
        self.assertContains(response, "9999")
        self.assertContains(response, "Minh")
        self.assertContains(response, "not on the board")
