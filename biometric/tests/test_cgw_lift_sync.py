"""
Floor pushes to the lift board (specs/005-cgw-lift-gateway, T026): the entry,
removal, retries, independence from face enrolment, and what queues a push.
"""

from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase

from biometric.cgw import connection, lift_sync  # noqa: F401 (hooks)
from biometric.ebkn import gateway, sync  # noqa: F401
from biometric.models import EmployeeFacePhoto  # noqa: F401
from biometric.models import (
    BiometricEmployees,
    EbknUserState,
    LiftUserState,
    LiftUserSync,
)

from .access_fixtures import AccessWorld, assign, enrol, make_level, make_schedule
from .cgw_fake import ScriptedCgw, ok_responder, settle
from .cgw_fixtures import (
    FID_SERIAL,
    LIFT_SERIAL,
    TOKEN,
    make_board,
    make_child_fid,
    make_floors,
    make_gateway,
)


class LiftSyncBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("lsy")
        cls.gateway = make_gateway(company=cls.w.company)
        cls.fid = make_child_fid(cls.gateway)
        cls.board = make_board(cls.gateway)
        cls.floors = make_floors(cls.board)
        cls.schedule = make_schedule(company=cls.w.company)

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gw = gateway.Gateway()
        self.lan_map = enrol(self.fid, self.w.lan, 1001)
        LiftUserSync.objects.all().delete()

    def online(self, responder=None):
        cgw = ScriptedCgw(self.gw, responder=responder)
        cgw.login(TOKEN)
        cgw.child_status(FID_SERIAL, "F500")
        cgw.child_status(LIFT_SERIAL, "CLIFT")
        return cgw

    def drain(self):
        async def go():
            await lift_sync.drain(self.gw, self.board.pk)
            await settle(self.gw)

        async_to_sync(go)()

    def give(self, doors, **target):
        level = make_level(f"L{doors}", self.schedule, [], self.w.company)
        level.floors.set([self.floors[d] for d in doors])
        assign(level, **target)
        return level

    def power_entries(self, cgw):
        return [m for m in cgw.requests("setUserPower", serial=LIFT_SERIAL)]


class PushTests(LiftSyncBase):
    def test_a_person_with_floors_gets_their_full_entry(self):
        cgw = self.online()
        self.give([1, 5], employee=self.w.lan)
        self.drain()
        sent = self.power_entries(cgw)
        self.assertTrue(sent)
        raw = cgw.raw_requests("setUserPower")[-1]
        for fragment in (
            "<opType>1</opType>",
            "<cardSN>1001</cardSN>",
            "<timeGroup>0</timeGroup>",
            "<passTimes>0</passTimes>",
            "<isSuper>0</isSuper>",
            "<doorPower><doorId>1</doorId></doorPower><doorPower><doorId>5</doorId></doorPower>",
            "<beginExpDate>2000-01-01 00:00:00</beginExpDate>",
            "<endExpDate>2099-12-31 23:00:00</endExpDate>",
        ):
            self.assertIn(fragment, raw)
        state = LiftUserState.objects.get(board=self.board, user_id="1001")
        self.assertEqual(
            (state.floors, state.result, state.present), ([1, 5], "synced", True)
        )
        self.assertFalse(LiftUserSync.objects.exists())

    def test_losing_all_floors_removes_the_person(self):
        cgw = self.online()
        level = self.give([5], employee=self.w.lan)
        self.drain()
        level.assignments.all().delete()
        self.drain()
        raw = cgw.raw_requests("setUserPower")[-1]
        self.assertIn(
            "<powerList><opType>0</opType><cardSN>1001</cardSN></powerList>", raw
        )
        state = LiftUserState.objects.get(board=self.board, user_id="1001")
        self.assertEqual((state.result, state.present), ("removed", False))

    def test_unenrolled_or_inactive_people_are_removed(self):
        cgw = self.online()
        self.give([5], employee=self.w.lan)
        self.drain()
        BiometricEmployees.objects.filter(pk=self.lan_map.pk).delete()
        self.drain()
        self.assertIn("<opType>0</opType>", cgw.raw_requests("setUserPower")[-1])

    def test_a_refusal_keeps_the_row_with_the_reason(self):
        def responder(message):
            if message.name == "setUserPower":
                return {
                    "DeviceSerialNo": LIFT_SERIAL,
                    "GwResult": "OK",
                    "HttpStatus": "200",
                    "result": "false",
                    "message": "password error",
                }
            return ok_responder(message)

        self.online(responder)
        self.give([5], employee=self.w.lan)
        self.drain()
        row = LiftUserSync.objects.get(board=self.board, user_id="1001")
        self.assertIn("password error", row.last_error)
        self.assertEqual(LiftUserState.objects.get(user_id="1001").result, "failed")

    def test_a_refused_removal_keeps_the_row_and_failed_state(self):
        accepted = [False]

        def responder(message):
            if message.name == "setUserPower" and accepted[0]:
                return {
                    "DeviceSerialNo": LIFT_SERIAL,
                    "GwResult": "OK",
                    "HttpStatus": "200",
                    "result": "false",
                    "message": "user not found",
                }
            if message.name == "setUserPower":
                accepted[0] = True
            return ok_responder(message)

        cgw = self.online(responder)
        level = self.give([5], employee=self.w.lan)
        self.drain()
        self.assertTrue(accepted[0])
        level.assignments.all().delete()
        self.drain()
        self.assertIn("<opType>0</opType>", cgw.raw_requests("setUserPower")[-1])
        row = LiftUserSync.objects.get(board=self.board, user_id="1001")
        self.assertEqual(row.attempts, 1)
        self.assertIn("user not found", row.last_error)
        state = LiftUserState.objects.get(board=self.board, user_id="1001")
        self.assertEqual(state.result, "failed")
        self.assertIn("user not found", state.reason)
        # The board refused, so it may still have the person's access.
        self.assertTrue(state.present)

    def test_floors_do_not_wait_for_the_face(self):
        def responder(message):
            if message.name == "EnrollFaceByPhoto":
                return {
                    "DeviceSerialNo": FID_SERIAL,
                    "Result": "Fail",
                    "Reason": "No face",
                }
            return ok_responder(message)

        cgw = self.online(responder)
        EbknUserState.objects.update_or_create(
            mapping=self.lan_map,
            defaults={"face": "rejected", "face_reason": "No face"},
        )
        self.give([5], employee=self.w.lan)
        self.drain()
        self.assertTrue(cgw.raw_requests("setUserPower"))
        self.assertEqual(LiftUserState.objects.get(user_id="1001").result, "synced")

    def test_offline_board_keeps_the_queue(self):
        self.give([5], employee=self.w.lan)
        self.drain()  # no gateway socket at all
        self.assertTrue(LiftUserSync.objects.filter(user_id="1001").exists())


class MarkingTests(LiftSyncBase):
    def queued(self):
        return set(LiftUserSync.objects.values_list("board_id", "user_id"))

    def test_level_floor_and_assignment_changes_queue_the_people(self):
        level = make_level("Floors", self.schedule, [], self.w.company)
        assign(level, employee=self.w.lan)
        LiftUserSync.objects.all().delete()
        level.floors.add(self.floors[5])
        self.assertEqual(self.queued(), {(self.board.pk, "1001")})
        LiftUserSync.objects.all().delete()
        level.assignments.all().delete()
        self.assertEqual(self.queued(), {(self.board.pk, "1001")})

    def test_floor_deletion_queues_its_levels_people(self):
        level = self.give([5, 7], employee=self.w.lan)
        LiftUserSync.objects.all().delete()
        self.floors[7].delete()
        self.assertEqual(self.queued(), {(self.board.pk, "1001")})
        self.assertTrue(level.pk)

    def test_enrolment_and_validity_changes_queue_lift_rows(self):
        enrol(self.fid, self.w.minh, 1002)
        self.assertIn((self.board.pk, "1002"), self.queued())
        LiftUserSync.objects.all().delete()
        from biometric.models import AccessValidityOverride

        AccessValidityOverride.objects.create(employee=self.w.lan)
        self.assertIn((self.board.pk, "1001"), self.queued())

    def test_direct_terminals_never_queue_lift_rows(self):
        from .ebkn_fixtures import make_terminal

        direct = make_terminal("DIRECT-1", state="approved", company_id=self.w.company)
        enrol(direct, self.w.hoa, 3)
        self.assertNotIn("3", {u for _b, u in self.queued()})
