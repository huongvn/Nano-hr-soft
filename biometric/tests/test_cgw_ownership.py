"""
ChildStatus ownership (specs/005-cgw-lift-gateway, R3 / spec Edge Cases).

A serial reported by an authenticated gateway may be created in that gateway's
company, updated, or moved to another gateway **of the same company**. It may
never be claimed by a gateway of a different company: that would let one
company take over another company's approved FID terminal or lift board.
"""

from unittest.mock import patch

from django.test import TestCase

from biometric.cgw import connection as cgw_connection  # noqa: F401 (binding)
from biometric.ebkn import gateway
from biometric.models import EbknTerminal, LiftBoard
from horilla.testkit.factories import make_company

from .cgw_fake import ScriptedCgw
from .cgw_fixtures import (
    FID_SERIAL,
    LIFT_SERIAL,
    TOKEN,
    make_board,
    make_child_fid,
    make_gateway,
)


class ChildOwnershipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company_a = make_company("Ownership A")
        cls.company_b = make_company("Ownership B")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gw = gateway.Gateway()
        self.gw_a = make_gateway(company=self.company_a)
        self.gw_b = make_gateway(serial="CGW-00000000F0B2", company=self.company_b)
        self.fid = make_child_fid(self.gw_a, state="approved")
        self.board = make_board(self.gw_a, state="approved")

    def login(self, gw):
        cgw = ScriptedCgw(self.gw, serial=gw.serial)
        cgw.login(TOKEN)
        return cgw

    def test_a_different_company_cannot_claim_a_fid_terminal(self):
        cgw = self.login(self.gw_b)
        cgw.child_status(
            FID_SERIAL,
            "F500",
            online="0",
            last_seen="2099-01-01 00:00:00",
            firmware="9.9",
        )
        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        self.assertEqual(fid.gateway_id, self.gw_a.pk)
        self.assertEqual(fid.device.company_id_id, self.company_a.pk)
        self.assertTrue(fid.online_via_gateway)
        self.assertNotEqual(fid.child_firmware, "9.9")
        self.assertNotIn(fid.pk, self.gw.by_terminal)
        self.assertEqual(cgw.responses("ChildStatus")[-1].fields["Result"], "OK")

    def test_a_different_company_cannot_claim_a_lift_board(self):
        cgw = self.login(self.gw_b)
        cgw.child_status(
            LIFT_SERIAL,
            "CLIFT",
            online="0",
            last_seen="2099-01-01 00:00:00",
            firmware="9.9",
        )
        board = LiftBoard.objects.entire().get(serial=LIFT_SERIAL)
        self.assertEqual(board.gateway_id, self.gw_a.pk)
        self.assertEqual(board.company_id_id, self.company_a.pk)
        self.assertTrue(board.online)
        self.assertNotEqual(board.firmware, "9.9")
        self.assertNotIn(board.pk, self.gw.by_board)
        self.assertEqual(cgw.responses("ChildStatus")[-1].fields["Result"], "OK")

    def test_a_same_company_gateway_move_keeps_state_and_approval(self):
        other = make_gateway(serial="CGW-00000000F0A2", company=self.company_a)
        cgw = self.login(other)
        cgw.child_status(FID_SERIAL, "F500", last_seen="2099-01-01 00:00:00")
        cgw.child_status(LIFT_SERIAL, "CLIFT", last_seen="2099-01-01 00:00:00")
        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        board = LiftBoard.objects.entire().get(serial=LIFT_SERIAL)
        self.assertEqual((fid.gateway_id, fid.state), (other.pk, "approved"))
        self.assertEqual((board.gateway_id, board.state), (other.pk, "approved"))

    def test_the_owning_gateway_can_still_update_its_children(self):
        cgw = self.login(self.gw_a)
        cgw.child_status(
            FID_SERIAL,
            "F500",
            online="0",
            last_seen="2099-01-01 00:00:00",
            firmware="2.0",
        )
        cgw.child_status(
            LIFT_SERIAL,
            "CLIFT",
            online="0",
            last_seen="2099-01-01 00:00:00",
            firmware="2.0",
        )
        fid = EbknTerminal.objects.get(serial_no=FID_SERIAL)
        board = LiftBoard.objects.entire().get(serial=LIFT_SERIAL)
        self.assertFalse(fid.online_via_gateway)
        self.assertEqual(fid.child_firmware, "2.0")
        self.assertFalse(board.online)
        self.assertEqual(board.firmware, "2.0")

    def test_new_serials_are_created_for_the_reporting_gateway(self):
        cgw = self.login(self.gw_b)
        cgw.child_status("FHUI-FID-B", "F500")
        cgw.child_status("LIFT-00000000000FF00B", "CLIFT")
        fid = EbknTerminal.objects.get(serial_no="FHUI-FID-B")
        board = LiftBoard.objects.entire().get(serial="LIFT-00000000000FF00B")
        self.assertEqual((fid.gateway_id, fid.state), (self.gw_b.pk, "pending"))
        self.assertEqual(fid.device.company_id_id, self.company_b.pk)
        self.assertEqual((board.gateway_id, board.state), (self.gw_b.pk, "pending"))
        self.assertEqual(board.company_id_id, self.company_b.pk)

    def test_an_inconsistent_child_row_is_not_bound_to_a_foreign_gateway(self):
        # A stale move may have set the gateway FK without moving the device
        # itself to that gateway's company. Binding must still refuse it.
        self.fid.gateway = self.gw_b
        self.fid.save(update_fields=["gateway"])
        cgw = self.login(self.gw_b)
        cgw.child_status(FID_SERIAL, "F500")
        self.assertNotIn(self.fid.pk, self.gw.by_terminal)
