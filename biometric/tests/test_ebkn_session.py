"""Register / Login / KeepAlive trust rules (specs/002-ebkn-faceid, T005)."""

from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from biometric.ebkn import codec, session
from biometric.models import EbknTerminal, EbknUnknownAttempt

from .ebkn_fixtures import make_terminal


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class RegisterTests(TestCase):
    def test_unknown_serial_is_refused_and_listed(self):
        result = session.register("NEW-1", "F500", "10.0.0.5")
        self.assertEqual(result.result, session.FAIL)
        self.assertTrue(result.close)
        attempt = EbknUnknownAttempt.objects.get(serial_no="NEW-1")
        self.assertEqual((attempt.attempts, attempt.last_ip), (1, "10.0.0.5"))
        self.assertFalse(EbknTerminal.objects.exists())

    def test_unknown_attempt_written_at_most_once_a_minute(self):
        now = timezone.now()
        session.register("NEW-1", now=now)
        session.register("NEW-1", now=now + timedelta(seconds=30))
        self.assertEqual(EbknUnknownAttempt.objects.get().attempts, 1)
        session.register("NEW-1", now=now + timedelta(seconds=61))
        self.assertEqual(EbknUnknownAttempt.objects.get().attempts, 2)

    def test_known_serial_gets_new_token_stored_as_hash_only(self):
        terminal = make_terminal()
        result = session.register("F500-0001", "F500", "10.0.0.5")
        self.assertEqual(result.result, session.OK)
        self.assertEqual(result.terminal_id, terminal.pk)
        self.assertFalse(result.trusted)
        terminal.refresh_from_db()
        self.assertEqual(terminal.token_hash, session.hash_token(result.token))
        self.assertNotEqual(terminal.token_hash, result.token)
        self.assertEqual(terminal.state, EbknTerminal.STATE_PENDING)
        self.assertEqual(terminal.terminal_type, "F500")
        self.assertTrue(terminal.connected)

    def test_approved_terminal_registering_again_goes_back_to_pending(self):
        terminal = make_terminal(state=EbknTerminal.STATE_APPROVED)
        result = session.register("F500-0001")
        self.assertEqual(result.result, session.OK)
        terminal.refresh_from_db()
        self.assertEqual(terminal.state, EbknTerminal.STATE_PENDING)
        self.assertIn("Registered again", terminal.state_reason)

    def test_blocked_terminal_is_refused(self):
        terminal = make_terminal(state=EbknTerminal.STATE_BLOCKED)
        result = session.register("F500-0001")
        self.assertEqual(result.result, session.FAIL)
        self.assertTrue(result.close)
        terminal.refresh_from_db()
        self.assertEqual((terminal.state, terminal.token_hash), ("blocked", ""))

    def test_invalid_serial_refused_before_any_write(self):
        for serial in ("", "a b", "<script>", "x" * 65, "ä"):
            result = session.register(serial)
            self.assertEqual(result.result, session.FAIL)
            self.assertTrue(result.close)
        self.assertFalse(EbknUnknownAttempt.objects.exists())


class LoginTests(TestCase):
    def setUp(self):
        self.terminal = make_terminal()
        self.token = session.register("F500-0001").token

    def test_pending_with_right_token_is_held_but_not_trusted(self):
        result = session.login("F500-0001", self.token)
        self.assertEqual(result.result, session.FAIL_ACCESS_DENIED)
        self.assertEqual(result.terminal_id, self.terminal.pk)
        self.assertFalse(result.trusted)

    def test_approved_with_right_token_is_ok(self):
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="approved")
        result = session.login("F500-0001", self.token, "10.0.0.9")
        self.assertEqual(result.result, session.OK)
        self.assertTrue(result.trusted)
        self.terminal.refresh_from_db()
        self.assertEqual(self.terminal.last_ip, "10.0.0.9")

    def test_wrong_or_missing_token(self):
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="approved")
        for token in ("nope", "", None):
            result = session.login("F500-0001", token)
            self.assertEqual(result.result, session.FAIL_UNKNOWN_TOKEN)
            self.assertIsNone(result.terminal_id)

    def test_blocked_is_denied(self):
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="blocked")
        result = session.login("F500-0001", self.token)
        self.assertEqual(result.result, session.FAIL_ACCESS_DENIED)
        self.assertIsNone(result.terminal_id)
        self.assertTrue(result.close)

    def test_unknown_serial(self):
        result = session.login("OTHER-1", self.token)
        self.assertEqual(result.result, session.FAIL_UNKNOWN_TOKEN)
        self.assertTrue(EbknUnknownAttempt.objects.filter(serial_no="OTHER-1").exists())

    def test_token_from_before_reregister_no_longer_works(self):
        EbknTerminal.objects.filter(pk=self.terminal.pk).update(state="approved")
        session.register("F500-0001")
        self.assertEqual(
            session.login("F500-0001", self.token).result, session.FAIL_UNKNOWN_TOKEN
        )


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class KeepAliveTests(TestCase):
    def test_updates_clock_and_replies_server_time(self):
        terminal = make_terminal(state="approved")
        now = timezone.now()
        dev = codec.format_device_time(now + timedelta(minutes=7))
        server_time = session.keep_alive(terminal.pk, dev, "10.0.0.5", now=now)
        self.assertEqual(server_time, codec.format_device_time(now))
        terminal.refresh_from_db()
        self.assertEqual(terminal.last_seen, now)
        self.assertEqual(terminal.clock_checked_at, now)
        self.assertAlmostEqual(terminal.clock_drift_seconds, 420, delta=1)
        self.assertTrue(terminal.clock_drift_flagged)

    def test_bad_device_time_still_counts_as_alive(self):
        terminal = make_terminal(state="approved")
        session.keep_alive(terminal.pk, "garbage")
        terminal.refresh_from_db()
        self.assertTrue(terminal.connected)
        self.assertIsNone(terminal.device_clock)


class StaleTests(TestCase):
    def test_silent_terminal_marked_offline(self):
        now = timezone.now()
        quiet = make_terminal("Q-1", state="approved")
        lively = make_terminal("L-1", state="approved")
        EbknTerminal.objects.filter(pk=quiet.pk).update(
            connected=True, last_seen=now - timedelta(seconds=120)
        )
        EbknTerminal.objects.filter(pk=lively.pk).update(
            connected=True, last_seen=now - timedelta(seconds=20)
        )
        self.assertEqual(session.mark_stale(now), [quiet.pk])
        quiet.refresh_from_db()
        lively.refresh_from_db()
        self.assertEqual((quiet.status, lively.status), ("offline", "online"))
