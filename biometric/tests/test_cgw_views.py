"""Gateways screens (specs/005-cgw-lift-gateway, T010; T027, T036, T040 add more)."""

from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from biometric.models import (
    CgwCommand,
    CgwGateway,
    EbknTerminal,
    EbknUnknownAttempt,
    LiftBoard,
)
from horilla.testkit.factories import make_company

from .access_fixtures import AccessWorld
from .cgw_fixtures import make_board, make_child_fid, make_gateway


class CgwViewBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("cgwv")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gateway = make_gateway(company=self.w.company, state="pending")
        self.fid = make_child_fid(self.gateway, state="pending")
        self.board = make_board(self.gateway, state="pending")
        self.client.force_login(self.w.manager)


class GatewayListTests(CgwViewBase):
    def test_list_shows_gateways_and_unknown_serials(self):
        EbknUnknownAttempt.objects.create(
            serial_no="CGW-0000000000AB", terminal_type="CGW"
        )
        EbknUnknownAttempt.objects.create(serial_no="F500-9", terminal_type="F500")
        response = self.client.get(reverse("cgw-gateways"))
        self.assertContains(response, self.gateway.serial)
        self.assertContains(response, "CGW-0000000000AB")
        self.assertNotContains(response, "F500-9")
        self.assertNotContains(response, "Horilla")

    def test_add_an_unknown_gateway(self):
        EbknUnknownAttempt.objects.create(
            serial_no="CGW-0000000000AB", terminal_type="CGW"
        )
        self.client.post(
            reverse("cgw-gateway-add"),
            {"serial": "CGW-0000000000AB", "company_id": self.w.company.pk},
        )
        added = CgwGateway.objects.get(serial="CGW-0000000000AB")
        self.assertEqual(
            (added.state, added.company_id_id), ("pending", self.w.company.pk)
        )
        self.assertFalse(
            EbknUnknownAttempt.objects.filter(serial_no="CGW-0000000000AB").exists()
        )

    def test_view_only_users_see_no_actions(self):
        self.client.force_login(self.w.viewer)
        response = self.client.get(reverse("cgw-gateway", args=[self.gateway.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response, reverse("cgw-gateway-state", args=[self.gateway.pk, "approve"])
        )

    def test_other_companies_are_hidden(self):
        other = make_gateway(
            serial="CGW-00000000F0FF", company=make_company("Other Gw Ltd")
        )
        session = self.client.session
        session["selected_company"] = str(self.w.company.pk)
        session.save()
        response = self.client.get(reverse("cgw-gateways"))
        self.assertNotContains(response, other.serial)


class GatewayApprovalTests(CgwViewBase):
    def test_gateway_page_lists_its_devices(self):
        response = self.client.get(reverse("cgw-gateway", args=[self.gateway.pk]))
        self.assertContains(response, self.fid.serial_no)
        self.assertContains(response, self.board.serial)

    def test_approve_block_and_unblock(self):
        url = lambda action: reverse(
            "cgw-gateway-state", args=[self.gateway.pk, action]
        )  # noqa: E731
        self.client.post(url("approve"))
        self.assertEqual(CgwGateway.objects.get(pk=self.gateway.pk).state, "approved")
        self.client.post(url("block"))
        self.assertEqual(CgwGateway.objects.get(pk=self.gateway.pk).state, "blocked")
        self.client.post(url("unblock"))
        self.assertEqual(CgwGateway.objects.get(pk=self.gateway.pk).state, "approved")
        kinds = list(
            CgwCommand.objects.order_by("pk").values_list("kind", "requested_by")
        )
        self.assertEqual(
            kinds,
            [
                ("approve", self.w.manager.pk),
                ("block", self.w.manager.pk),
                ("unblock", self.w.manager.pk),
            ],
        )

    def test_children_are_approved_separately(self):
        self.client.post(
            reverse(
                "cgw-child-state", args=[self.gateway.pk, "fid", self.fid.pk, "approve"]
            )
        )
        self.client.post(
            reverse(
                "cgw-child-state",
                args=[self.gateway.pk, "lift", self.board.pk, "approve"],
            )
        )
        self.assertEqual(EbknTerminal.objects.get(pk=self.fid.pk).state, "approved")
        self.assertEqual(LiftBoard.objects.get(pk=self.board.pk).state, "approved")
        self.assertEqual(CgwCommand.objects.filter(kind="approve_child").count(), 2)

    def test_writes_need_the_permission_and_post(self):
        self.client.force_login(self.w.viewer)
        response = self.client.post(
            reverse("cgw-gateway-state", args=[self.gateway.pk, "approve"])
        )
        self.assertIn(response.status_code, (302, 403))
        self.assertEqual(CgwGateway.objects.get(pk=self.gateway.pk).state, "pending")
        self.client.force_login(self.w.manager)
        self.client.get(reverse("cgw-gateway-state", args=[self.gateway.pk, "approve"]))
        # GET never changes state (Horilla may render its own 405 page).
        self.assertEqual(CgwGateway.objects.get(pk=self.gateway.pk).state, "pending")


class LiftBoardViewTests(CgwViewBase):
    """Board page, floors editor, level floors (T027)."""

    def setUp(self):
        super().setUp()
        from biometric.models import LiftBoard

        LiftBoard.objects.filter(pk=self.board.pk).update(state="approved")
        EbknTerminal.objects.filter(pk=self.fid.pk).update(state="approved")

    def floors_post(self, rows):
        data = {
            "form-TOTAL_FORMS": str(len(rows)),
            "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0",
            "form-MAX_NUM_FORMS": "64",
        }
        for i, (door, name, lobby) in enumerate(rows):
            data[f"form-{i}-door_id"] = str(door)
            data[f"form-{i}-name"] = name
            if lobby:
                data[f"form-{i}-is_lobby"] = "on"
        return data

    def test_floors_editor_saves_and_validates(self):
        from biometric.models import LiftFloor

        url = reverse("cgw-board-floors", args=[self.board.pk])
        self.client.post(
            url,
            self.floors_post([(1, "Lobby", True), (5, "Floor 4 – Accounting", False)]),
        )
        self.assertEqual(
            list(
                LiftFloor.objects.filter(board=self.board).values_list(
                    "door_id", "name", "is_lobby"
                )
            ),
            [(1, "Lobby", True), (5, "Floor 4 – Accounting", False)],
        )
        response = self.client.post(
            url, self.floors_post([(1, "A", True), (2, "B", True), (70, "C", False)])
        )
        self.assertContains(response, "64")
        self.assertContains(response, "lobby")
        self.assertEqual(LiftFloor.objects.filter(board=self.board).count(), 2)

    def test_board_page_lists_people_with_floors_and_sync(self):
        from .access_fixtures import assign, enrol, make_level, make_schedule
        from .cgw_fixtures import make_floors

        floors = make_floors(self.board)
        enrol(self.fid, self.w.lan, 1001)
        level = make_level(
            "Lift A", make_schedule(company=self.w.company), [], self.w.company
        )
        level.floors.set([floors[1], floors[5]])
        assign(level, employee=self.w.lan)
        response = self.client.get(reverse("cgw-board", args=[self.board.pk]))
        self.assertContains(response, "Lan")
        self.assertContains(response, "Floor 4")
        self.assertContains(response, "Waiting")
        self.assertNotContains(response, "Horilla")

    def test_a_level_can_give_floors_only(self):
        from biometric.models import AccessLevel

        from .access_fixtures import make_schedule
        from .cgw_fixtures import make_floors

        floors = make_floors(self.board)
        schedule = make_schedule(company=self.w.company)
        response = self.client.post(
            reverse("access-level-create"),
            {
                "name": "Lift only",
                "company_id": self.w.company.pk,
                "schedule": schedule.pk,
                "floors": [floors[1].pk, floors[5].pk],
                "employees": [self.w.lan.pk],
            },
        )
        self.assertEqual(
            response.status_code, 302, getattr(response, "content", b"")[:300]
        )
        level = AccessLevel.objects.get(name="Lift only")
        self.assertEqual(sorted(level.floors.values_list("door_id", flat=True)), [1, 5])

    def test_a_level_needs_a_terminal_or_a_floor(self):
        from .access_fixtures import make_schedule

        response = self.client.post(
            reverse("access-level-create"),
            {
                "name": "Nothing",
                "company_id": self.w.company.pk,
                "schedule": make_schedule(company=self.w.company).pk,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "at least one terminal or floor")

    def test_employee_access_page_shows_lift_floors(self):
        from .access_fixtures import assign, enrol, make_level, make_schedule
        from .cgw_fixtures import make_floors

        floors = make_floors(self.board)
        enrol(self.fid, self.w.lan, 1001)
        level = make_level(
            "Lift A", make_schedule(company=self.w.company), [], self.w.company
        )
        level.floors.set([floors[5], floors[7]])
        assign(level, employee=self.w.lan)
        CgwGateway.objects.filter(pk=self.gateway.pk).update(lift_mode="direct")
        response = self.client.get(reverse("access-employee", args=[self.w.lan.pk]))
        self.assertContains(response, "Main lift")
        self.assertContains(response, "Floor 6")
        self.assertContains(response, "direct mode")
