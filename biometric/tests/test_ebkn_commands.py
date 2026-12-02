"""Sync time and fetch logs, run by the gateway (specs/002-ebkn-faceid, T012)."""

import time as clock
from datetime import date, datetime, time, timedelta

from asgiref.sync import async_to_sync
from django.test import TestCase, override_settings
from django.utils import timezone

from biometric.ebkn import codec, commands, gateway, logs
from biometric.models import EbknCommand, EbknLog, EbknTerminal

from .ebkn_fake import ScriptedTerminal, drain
from .ebkn_fixtures import make_terminal

DAY = date(2026, 11, 30)


def at(day, hh, mm=0):
    return timezone.make_aware(datetime.combine(day, time(hh, mm)))


def glog_responder(stored):
    """Terminal log store: list of (LogID, user, aware time)."""

    def entry(item):
        log_id, user, moment = item
        return {
            "Result": "OK",
            "LogID": str(log_id),
            "UserID": user,
            "Time": codec.format_device_time(moment),
            "AttendStat": "Duty On",
        }

    def respond(message):
        if message.name == "GetFirstGlog":
            since = codec.parse_device_time(message.get("StartTime"))
            for item in stored:
                if item[2] >= since:
                    return entry(item)
            return {"Result": "Fail"}
        if message.name == "GetNextGlog":
            pos = int(message.get("BeginLogPos"))
            for item in stored:
                if item[0] >= pos:
                    return entry(item)
            return {"Result": "Fail"}
        return {"Result": "OK"}

    return respond


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class CommandTests(TestCase):
    def setUp(self):
        self.terminal = make_terminal("GATE-1", state=EbknTerminal.STATE_APPROVED)
        self.gw = gateway.Gateway()

    def run_queued(self):
        async_to_sync(drain)(self.gw, commands.run_queued)

    def test_sync_time_sets_server_local_time_and_reads_clock_back(self):
        def respond(message):
            if message.name == "GetTime":
                return {"Result": "OK", "Time": codec.format_device_time()}
            return {"Result": "OK"}

        term = ScriptedTerminal(self.gw, self.terminal.pk, "GATE-1", respond)
        command = commands.queue(self.terminal, EbknCommand.SYNC_TIME)
        before = timezone.now().replace(microsecond=0)
        self.run_queued()
        command.refresh_from_db()
        self.assertEqual(command.status, "done", command.result)
        sent = codec.parse_device_time(term.requests("SetTime")[0].get("Time"))
        self.assertLessEqual(abs((sent - before).total_seconds()), 2)
        self.assertLessEqual(abs(command.result["drift_seconds"]), 2)
        self.terminal.refresh_from_db()
        self.assertIsNotNone(self.terminal.device_clock)

    def test_fetch_logs_adds_only_missing_logs_in_range(self):
        stored = [
            (10, "1001", at(DAY - timedelta(days=1), 17)),
            (11, "1001", at(DAY, 8)),
            (12, "1001", at(DAY, 17)),
            (13, "1001", at(DAY + timedelta(days=1), 8)),
        ]
        term = ScriptedTerminal(
            self.gw, self.terminal.pk, "GATE-1", glog_responder(stored)
        )
        logs.store_log(
            self.terminal.pk,
            {
                "LogID": "11",
                "UserID": "1001",
                "Time": codec.format_device_time(at(DAY, 8)),
            },
        )
        command = commands.queue(
            self.terminal, EbknCommand.FETCH_LOGS, begin=DAY.isoformat()
        )
        self.run_queued()
        command.refresh_from_db()
        self.assertEqual(command.status, "done", command.result)
        self.assertEqual(command.result, {"new": 1, "known": 1, "skipped": 0})
        self.assertEqual(term.requests("GetFirstGlog")[0].get("BeginLogPos"), "0")
        self.assertEqual(
            [m.get("BeginLogPos") for m in term.requests("GetNextGlog")], ["12", "13"]
        )
        self.assertEqual(
            sorted(EbknLog.objects.values_list("log_id", flat=True)), ["11", "12"]
        )
        self.assertTrue(
            EbknLog.objects.filter(log_id="12", source=EbknLog.SOURCE_REFETCH).exists()
        )

        again = commands.queue(
            self.terminal, EbknCommand.FETCH_LOGS, begin=DAY.isoformat()
        )
        self.run_queued()
        again.refresh_from_db()
        self.assertEqual(again.result, {"new": 0, "known": 2, "skipped": 0})
        self.assertEqual(EbknLog.objects.count(), 2)

    @override_settings(HORILLA_EBKN_REQUEST_TIMEOUT=1)
    def test_silent_terminal_fails_without_holding_up_another(self):
        other = make_terminal("GATE-2", state=EbknTerminal.STATE_APPROVED)
        ScriptedTerminal(self.gw, self.terminal.pk, "GATE-1", lambda message: None)
        ScriptedTerminal(
            self.gw,
            other.pk,
            "GATE-2",
            lambda m: {"Result": "OK", "Time": codec.format_device_time()},
        )
        slow = commands.queue(self.terminal, EbknCommand.SYNC_TIME)
        fast = commands.queue(other, EbknCommand.SYNC_TIME)
        started = clock.monotonic()
        self.run_queued()
        self.assertLess(clock.monotonic() - started, 5)
        slow.refresh_from_db()
        fast.refresh_from_db()
        self.assertEqual(slow.status, "failed")
        self.assertIn("did not answer", slow.result["error"])
        self.assertEqual(fast.status, "done")

    def test_command_for_offline_terminal_gives_up(self):
        command = commands.queue(self.terminal, EbknCommand.SYNC_TIME)
        EbknCommand.objects.filter(pk=command.pk).update(
            created_at=timezone.now() - timedelta(minutes=5)
        )
        self.run_queued()
        command.refresh_from_db()
        self.assertEqual(command.status, "failed")

    def test_queued_for_offline_terminal_waits_at_first(self):
        command = commands.queue(self.terminal, EbknCommand.SYNC_TIME)
        self.run_queued()
        command.refresh_from_db()
        self.assertEqual(command.status, "queued")


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class ImportUsersCommandTests(TestCase):
    def test_reads_every_user_without_linking_anything(self):
        from biometric.models import BiometricEmployees

        terminal = make_terminal("GATE-9", state=EbknTerminal.STATE_APPROVED)
        gw = gateway.Gateway()
        users = [("1", "Nguyễn A", "Yes"), ("2", "Trần B", "No"), ("3", "Lê C", "Yes")]
        cursor = {"i": 0}

        def respond(message):
            if message.name not in ("GetFirstUserData", "GetNextUserData"):
                return {"Result": "OK"}
            if message.name == "GetFirstUserData":
                cursor["i"] = 0
            user_id, name, face = users[cursor["i"]]
            cursor["i"] += 1
            return {
                "Result": "OK",
                "UserID": user_id,
                "Name": codec.encode_name(name),
                "Enabled": "Yes",
                "FaceEnrolled": face,
                "More": "Yes" if cursor["i"] < len(users) else "No",
            }

        ScriptedTerminal(gw, terminal.pk, "GATE-9", respond)
        command = commands.queue(terminal, EbknCommand.IMPORT_USERS)
        async_to_sync(drain)(gw, commands.run_queued)
        command.refresh_from_db()
        self.assertEqual(command.status, "done", command.result)
        self.assertEqual(
            [(u["user_id"], u["name"], u["face"]) for u in command.result["users"]],
            [("1", "Nguyễn A", True), ("2", "Trần B", False), ("3", "Lê C", True)],
        )
        self.assertFalse(BiometricEmployees.objects.exists())


class ReadSettingCommandTests(TestCase):
    def test_keeps_every_value_the_terminal_returns(self):
        terminal = make_terminal("GATE-7", state=EbknTerminal.STATE_APPROVED)
        gw = gateway.Gateway()

        def respond(message):
            if message.name == "GetDeviceInfoExt":
                return {
                    "ParamName": message.get("ParamName"),
                    "Value1": "1",
                    "Value2": "pool.ntp.org",
                    "Value3": "8",
                    "Result": "OK",
                }
            return {"Result": "OK"}

        term = ScriptedTerminal(gw, terminal.pk, "GATE-7", respond)
        command = commands.queue(terminal, EbknCommand.READ_SETTING, param="NTPServer")
        async_to_sync(drain)(gw, commands.run_queued)
        command.refresh_from_db()
        self.assertEqual(command.status, "done", command.result)
        self.assertEqual(
            term.requests("GetDeviceInfoExt")[0].get("ParamName"), "NTPServer"
        )
        self.assertEqual(command.result["param"], "NTPServer")
        self.assertEqual(command.result["fields"]["Value2"], "pool.ntp.org")
        self.assertEqual(command.result["fields"]["Value3"], "8")


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class SetTimeZoneCommandTests(TestCase):
    def setUp(self):
        self.terminal = make_terminal("GATE-8", state=EbknTerminal.STATE_APPROVED)
        self.gw = gateway.Gateway()
        self.ntp = {
            "Value1": "1.cn.pool.ntp.org",
            "Value2": "480",
            "Value3": "60",
            "Value4": "",
            "Value5": "",
        }

    def terminal_answers(self, accept=True):
        def respond(message):
            if message.name == "GetDeviceInfoExt":
                return dict(self.ntp, ParamName="NTPServer", Result="OK")
            if message.name == "SetDeviceInfoExt":
                if accept:
                    for key in self.ntp:
                        self.ntp[key] = (
                            message.get(key, "")
                            if key in message.fields
                            else self.ntp[key]
                        )
                return {"ParamName": "NTPServer", "Result": "OK" if accept else "Fail"}
            if message.name == "GetTime":
                return {"Result": "OK", "Time": codec.format_device_time()}
            return {"Result": "OK"}

        return ScriptedTerminal(self.gw, self.terminal.pk, "GATE-8", respond)

    def run_it(self):
        command = commands.queue(self.terminal, EbknCommand.SET_TIME_ZONE)
        async_to_sync(drain)(self.gw, commands.run_queued)
        command.refresh_from_db()
        return command

    def test_sets_only_the_offset_then_syncs_the_clock(self):
        term = self.terminal_answers()
        command = self.run_it()
        self.assertEqual(command.status, "done", command.result)
        (sent,) = term.requests("SetDeviceInfoExt")
        self.assertEqual(sent.get("ParamName"), "NTPServer")
        self.assertEqual(sent.get("Value1"), "1.cn.pool.ntp.org")
        self.assertEqual(sent.get("Value2"), "420")
        self.assertEqual(sent.get("Value3"), "60")
        self.assertEqual(
            (command.result["before"], command.result["after"]), ("480", "420")
        )
        self.assertEqual(len(term.requests("SetTime")), 1)
        self.assertLessEqual(abs(command.result["drift_seconds"]), 2)

    def test_refusal_is_reported(self):
        self.terminal_answers(accept=False)
        command = self.run_it()
        self.assertEqual(command.status, "failed")
        self.assertIn("Fail", command.result["error"])

    def test_offset_formatting(self):
        self.assertEqual(commands.format_offset(420), "UTC+07:00")
        self.assertEqual(commands.format_offset("480"), "UTC+08:00")
        self.assertEqual(commands.format_offset(-330), "UTC-05:30")
        self.assertEqual(commands.install_offset_minutes(), 420)
