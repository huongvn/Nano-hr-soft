"""Gateway Register / Login / KeepAlive (specs/005-cgw-lift-gateway, T008)."""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from biometric.cgw import session
from biometric.ebkn import gateway
from biometric.models import CgwGateway, EbknUnknownAttempt

from .cgw_fake import ScriptedCgw
from .cgw_fixtures import GW_SERIAL, TOKEN, make_gateway


class CgwSessionTests(TestCase):
    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.gw = gateway.Gateway()

    def test_unknown_serial_is_refused_and_listed(self):
        cgw = ScriptedCgw(self.gw)
        reply = cgw.register()
        self.assertEqual(reply.fields["Result"], "Fail")
        attempt = EbknUnknownAttempt.objects.get(serial_no=GW_SERIAL)
        self.assertEqual(attempt.terminal_type, "CGW")
        self.assertTrue(cgw.ws.closed)

    def test_register_issues_a_token_and_leaves_it_pending(self):
        make_gateway(state="pending", token=None)
        cgw = ScriptedCgw(self.gw)
        reply = cgw.register()
        self.assertEqual(reply.fields["Result"], "OK")
        self.assertTrue(reply.fields["Token"])
        self.assertFalse(cgw.conn.trusted)

    def test_an_approved_gateway_registering_again_goes_back_to_pending(self):
        make_gateway(state="approved")
        ScriptedCgw(self.gw).register()
        gw = CgwGateway.objects.get(serial=GW_SERIAL)
        self.assertEqual(gw.state, "pending")
        self.assertIn("Registered again", gw.state_reason)

    def test_login_results(self):
        make_gateway(state="approved")
        cgw = ScriptedCgw(self.gw)
        self.assertEqual(cgw.login("wrong").fields["Result"], "FailUnknownToken")
        self.assertEqual(cgw.login(TOKEN).fields["Result"], "OK")
        self.assertTrue(cgw.conn.trusted)
        CgwGateway.objects.filter(serial=GW_SERIAL).update(state="blocked")
        cgw2 = ScriptedCgw(self.gw)
        self.assertEqual(cgw2.login(TOKEN).fields["Result"], "FailAccessDenied")

    def test_keep_alive_answers_with_server_time(self):
        make_gateway()
        cgw = ScriptedCgw(self.gw)
        cgw.login(TOKEN)
        cgw.event(
            "KeepAlive", trans=False, TerminalType="CGW", DevTime="2026-12-7-T15:22:34Z"
        )
        reply = cgw.responses("KeepAlive")[-1]
        self.assertEqual(reply.fields["Result"], "OK")
        self.assertTrue(reply.fields["ServerTime"])
        self.assertEqual(reply.fields["DevTime"], "2026-12-7-T15:22:34Z")

    def test_the_newest_connection_wins(self):
        make_gateway()
        first = ScriptedCgw(self.gw)
        first.login(TOKEN)
        second = ScriptedCgw(self.gw)
        second.login(TOKEN)
        self.assertTrue(first.ws.closed)
        self.assertIs(self.gw.by_gateway[second.conn.terminal_id], second.conn)

    def test_a_silent_gateway_is_marked_offline(self):
        gw = make_gateway()
        CgwGateway.objects.filter(pk=gw.pk).update(
            connected=True, last_seen=timezone.now() - timedelta(minutes=5)
        )
        self.assertEqual(session.mark_stale(), [gw.pk])
        self.assertFalse(CgwGateway.objects.get(pk=gw.pk).connected)
