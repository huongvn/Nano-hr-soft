"""Gateway socket ownership and live trust changes (specs/002-ebkn-faceid, T009/T016)."""

from asgiref.sync import async_to_sync
from django.test import TestCase

from biometric.ebkn import codec, gateway, session
from biometric.models import EbknTerminal

from .ebkn_fixtures import make_terminal
from .test_ebkn_logs import FakeSocket


def frame(name, **fields):
    return codec._build("Request", name, fields)


class GatewayTests(TestCase):
    def setUp(self):
        self.terminal = make_terminal("GATE-1")
        self.gw = gateway.Gateway()

    def connect(self):
        ws = FakeSocket()
        return ws, gateway.Connection(ws=ws, ip="10.0.0.5")

    def send(self, conn, text):
        async_to_sync(self.gw.handle_frame)(conn, text)

    def register_and_login(self):
        ws, conn = self.connect()
        self.send(conn, frame("Register", DeviceSerialNo="GATE-1", TerminalType="F500"))
        token = ws.sent[-1].get("Token")
        self.send(conn, frame("Login", DeviceSerialNo="GATE-1", Token=token))
        return ws, conn, token

    def test_pending_socket_is_trusted_as_soon_as_it_is_approved(self):
        ws, conn, _token = self.register_and_login()
        self.assertEqual(ws.sent[-1].get("Result"), session.FAIL_ACCESS_DENIED)
        self.assertFalse(conn.trusted)
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="approved")
        async_to_sync(self.gw.refresh_trust)()
        self.assertTrue(conn.trusted)

    def test_block_closes_the_socket_on_the_next_tick(self):
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="approved")
        ws, conn, _token = self.register_and_login()
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="approved")
        async_to_sync(self.gw.refresh_trust)()
        self.assertTrue(conn.trusted)
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="blocked")
        async_to_sync(self.gw.refresh_trust)()
        self.assertTrue(ws.closed)
        self.assertNotIn(self.terminal.pk, self.gw.by_terminal)
        self.terminal.refresh_from_db()
        self.assertFalse(self.terminal.connected)

    def test_newest_proven_socket_wins(self):
        old_ws, old_conn, token = self.register_and_login()
        new_ws, new_conn = self.connect()
        self.send(new_conn, frame("Login", DeviceSerialNo="GATE-1", Token=token))
        self.assertTrue(old_ws.closed)
        self.assertIs(self.gw.by_terminal[self.terminal.pk], new_conn)

    def test_wrong_token_does_not_take_over(self):
        old_ws, old_conn, _token = self.register_and_login()
        new_ws, new_conn = self.connect()
        self.send(new_conn, frame("Login", DeviceSerialNo="GATE-1", Token="guess"))
        self.assertEqual(new_ws.sent[-1].get("Result"), session.FAIL_UNKNOWN_TOKEN)
        self.assertFalse(old_ws.closed)
        self.assertIs(self.gw.by_terminal[self.terminal.pk], old_conn)

    def test_keepalive_before_login_is_ignored(self):
        ws, conn = self.connect()
        self.send(conn, codec.build_event("KeepAlive", DevTime="2026-1-1-T00:00:00Z"))
        self.assertEqual(ws.sent, [])
