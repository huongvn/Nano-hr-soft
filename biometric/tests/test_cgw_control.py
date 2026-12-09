"""Gateway monitoring and control (specs/005-cgw-lift-gateway, T040)."""

from datetime import timedelta
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from biometric.cgw import commands, connection  # noqa: F401 (poll hooks)
from biometric.ebkn import gateway
from biometric.models import CgwCommand, CgwGateway, GwAlert

from .access_fixtures import AccessWorld
from .cgw_fake import ScriptedCgw, settle
from .cgw_fixtures import TOKEN, make_gateway

STATUS = {
    "Time": "2026-12-07 10:00:00",
    "Firmware": "0.1.0",
    "IP": "192.168.1.229",
    "RSSI": "-55",
    "LiftTrigger": "wiegand",
    "LiftMode": "enable",
    "WiegandD0Gpio": "4",
    "WiegandD1Gpio": "5",
    "AllowedActions": "FACE",
}


def responder(**overrides):
    """The gateway side of the three control requests."""

    def answer(message):
        reply = {"DeviceSerialNo": message.fields.get("DeviceSerialNo", "")}
        if message.name == "GetGwStatus":
            reply.update({"Result": "OK", **STATUS})
        elif message.name == "SetGwConfig":
            reply.update({"Result": "OK", "Reason": ""})
        elif message.name == "RebootGw":
            reply["Result"] = "OK"
        reply.update(overrides)
        return reply

    return answer


class ControlCommandTests(TestCase):
    """T042: the queue, the runner and what the gateway actually receives."""

    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("cgwc")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gw = gateway.Gateway()
        self.gateway = make_gateway(company=self.w.company)

    def online(self, answer=None):
        cgw = ScriptedCgw(self.gw, responder=answer or responder())
        cgw.login(TOKEN)
        return cgw

    def drain(self):
        async def go():
            await commands.run_queued(self.gw)
            await settle(self.gw)

        async_to_sync(go)()

    def test_refresh_status_stores_the_answered_status(self):
        cgw = self.online()
        cmd = commands.queue(self.gateway, CgwCommand.GET_STATUS, self.w.manager)
        self.drain()
        self.gateway.refresh_from_db()
        self.assertEqual(self.gateway.status["IP"], "192.168.1.229")
        self.assertEqual(self.gateway.status["LiftMode"], "enable")
        self.assertEqual(
            cgw.requests("GetGwStatus")[0].fields["DeviceSerialNo"], self.gateway.serial
        )
        cmd.refresh_from_db()
        self.assertEqual((cmd.status, cmd.result["Result"]), ("done", "OK"))

    def test_set_config_sends_only_the_changed_fields(self):
        cgw = self.online()
        cmd = commands.queue(
            self.gateway,
            CgwCommand.SET_CONFIG,
            self.w.manager,
            changes={"LiftMode": "direct"},
        )
        self.drain()
        raw = cgw.raw_requests("SetGwConfig")[-1]
        self.assertIn("<LiftMode>direct</LiftMode>", raw)
        for tag in ("LiftTrigger", "WiegandD0Gpio", "WiegandD1Gpio", "AllowedActions"):
            self.assertNotIn(f"<{tag}>", raw)
        cmd.refresh_from_db()
        self.assertEqual(cmd.status, "done")

    def test_reboot_is_sent_and_recorded(self):
        cgw = self.online()
        cmd = commands.queue(self.gateway, CgwCommand.REBOOT, self.w.manager)
        self.drain()
        self.assertTrue(cgw.requests("RebootGw"))
        cmd.refresh_from_db()
        self.assertEqual((cmd.status, cmd.requested_by_id), ("done", self.w.manager.pk))

    def test_a_refused_answer_keeps_result_and_reason(self):
        self.online(responder(Result="Fail", Reason="BadValue:LiftMode"))
        cmd = commands.queue(
            self.gateway,
            CgwCommand.SET_CONFIG,
            self.w.manager,
            changes={"LiftMode": "direct"},
        )
        self.drain()
        cmd.refresh_from_db()
        self.assertEqual(cmd.status, "failed")
        self.assertEqual(cmd.result["Result"], "Fail")
        self.assertEqual(cmd.result["Reason"], "BadValue:LiftMode")

    def test_offline_command_waits_then_fails_clearly(self):
        cmd = commands.queue(self.gateway, CgwCommand.GET_STATUS, self.w.manager)
        self.drain()
        cmd.refresh_from_db()
        self.assertEqual(cmd.status, "queued")
        CgwCommand.objects.filter(pk=cmd.pk).update(
            created_at=timezone.now() - timedelta(minutes=3)
        )
        self.drain()
        cmd.refresh_from_db()
        self.assertEqual(cmd.status, "failed")
        self.assertIn("not connected", cmd.result["error"])


class ControlViewTests(TestCase):
    """T043: the gateway page's alerts and actions."""

    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("cgwcv")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gateway = make_gateway(company=self.w.company, state="approved")
        self.page = reverse("cgw-gateway", args=[self.gateway.pk])
        self.client.force_login(self.w.manager)

    def config_data(self, **changes):
        data = {
            "LiftTrigger": "wiegand",
            "LiftMode": "enable",
            "WiegandD0Gpio": "4",
            "WiegandD1Gpio": "5",
            "AllowedActions": ["FACE"],
        }
        data.update(changes)
        return data

    def test_alerts_are_listed_and_acknowledged(self):
        alert = GwAlert.objects.create(
            gateway=self.gateway,
            trans_id=7,
            code="FidOffline",
            detail="60 s",
            time=timezone.now(),
        )
        response = self.client.get(self.page)
        self.assertContains(response, "FaceID terminal offline")
        self.assertContains(response, "60 s")
        self.client.post(
            reverse("cgw-gateway-alert-ack", args=[self.gateway.pk, alert.pk])
        )
        alert.refresh_from_db()
        self.assertEqual(alert.acknowledged_by, self.w.manager)
        self.assertIsNotNone(alert.acknowledged_at)
        response = self.client.get(self.page)
        self.assertNotContains(response, "FaceID terminal offline")
        response = self.client.get(
            reverse("cgw-gateway-alerts", args=[self.gateway.pk])
        )
        self.assertContains(response, "FaceID terminal offline")
        self.assertContains(response, str(self.w.manager))

    def test_refresh_status_is_a_recorded_post(self):
        url = reverse("cgw-gateway-status", args=[self.gateway.pk])
        self.client.get(url)
        self.assertFalse(CgwCommand.objects.filter(kind=CgwCommand.GET_STATUS).exists())
        self.client.post(url)
        cmd = CgwCommand.objects.get(kind=CgwCommand.GET_STATUS)
        self.assertEqual(cmd.requested_by, self.w.manager)

    def test_settings_validate_and_send_only_changes(self):
        CgwGateway.objects.filter(pk=self.gateway.pk).update(status=STATUS)
        url = reverse("cgw-gateway-settings", args=[self.gateway.pk])
        for bad in (
            {"LiftMode": "wrong"},
            {"WiegandD0Gpio": "34"},
            {"AllowedActions": ["Bogus"]},
        ):
            response = self.client.post(url, self.config_data(**bad))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["config_form"].errors)
            self.assertFalse(CgwCommand.objects.exists())
        self.client.post(url, self.config_data(LiftMode="direct"))
        cmd = CgwCommand.objects.get(kind=CgwCommand.SET_CONFIG)
        self.assertEqual(cmd.args["changes"], {"LiftMode": "direct"})
        self.assertEqual(cmd.requested_by, self.w.manager)

    def test_reboot_needs_confirmation(self):
        url = reverse("cgw-gateway-reboot", args=[self.gateway.pk])
        self.client.post(url)
        self.assertFalse(CgwCommand.objects.filter(kind=CgwCommand.REBOOT).exists())
        self.client.post(url, {"confirm": "yes"})
        cmd = CgwCommand.objects.get(kind=CgwCommand.REBOOT)
        self.assertEqual(cmd.requested_by, self.w.manager)

    def test_view_users_have_no_controls(self):
        self.client.force_login(self.w.viewer)
        for name in (
            "cgw-gateway-status",
            "cgw-gateway-settings",
            "cgw-gateway-reboot",
        ):
            response = self.client.post(reverse(name, args=[self.gateway.pk]))
            self.assertIn(response.status_code, (302, 403))
        self.assertFalse(CgwCommand.objects.exists())
        page = self.client.get(self.page)
        self.assertNotContains(
            page, reverse("cgw-gateway-reboot", args=[self.gateway.pk])
        )

    def test_no_firmware_upgrade_action(self):
        page = self.client.get(self.page)
        self.assertNotContains(page, "FirmwareUpgradeHttp")
        self.assertNotContains(page, "Upgrade firmware")
        response = self.client.post(self.page + "firmware/")
        self.assertEqual(response.status_code, 404)

    def test_psram_is_a_status_tile(self):
        CgwGateway.objects.filter(pk=self.gateway.pk).update(
            status={"IP": "10.0.0.5", "PsramFree": "8321832"}
        )
        response = self.client.get(self.page)
        self.assertContains(response, "Free PSRAM")
        self.assertContains(response, "8321832")

    def test_an_offline_child_shows_the_reason_it_reported(self):
        from biometric.models import EbknTerminal

        from .cgw_fixtures import LIFT_SERIAL, make_board, make_child_fid

        fid = make_child_fid(self.gateway, state="approved", online=False)
        board = make_board(self.gateway, state="approved", online=False)
        EbknTerminal.objects.filter(pk=fid.pk).update(state_reason="timeout")
        from biometric.models import LiftBoard

        LiftBoard.objects.filter(pk=board.pk).update(state_reason="disconnected")
        response = self.client.get(self.page)
        self.assertContains(response, fid.serial_no)
        self.assertContains(response, "timeout")
        self.assertContains(response, LIFT_SERIAL)
        self.assertContains(response, "disconnected")
