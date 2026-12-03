"""
EBKN encoding and push of access rules (specs/004-access-control, T010 and
T028): zones, TimeSets, UserPeriod, push order, refusals.
"""

from datetime import date
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase

from biometric.ebkn import access as ebkn_access
from biometric.ebkn import gateway, sync
from biometric.models import (
    AccessControlSetting,
    AccessValidityOverride,
    EbknAccessZone,
    EbknLog,
    EbknUserState,
    EbknUserSync,
)

from .access_fixtures import (
    OFFICE,
    TODAY,
    AccessWorld,
    assign,
    make_level,
    make_schedule,
    set_work_dates,
    week,
)
from .ebkn_fake import ScriptedTerminal
from .test_ebkn_logs import DAY, EbknLogTestBase, local

NEVER = [[0, 0]] * 7
ANY = [[0, 1439]] * 7


class EncoderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("enc")

    def test_sections_are_sunday_first_with_an_inclusive_end(self):
        pattern = ((420, 1140), None, None, None, None, (420, 720), (0, 1440))
        self.assertEqual(
            ebkn_access.to_sections(pattern),
            [[0, 1439], [420, 1139], [0, 0], [0, 0], [0, 0], [0, 0], [420, 719]],
        )

    def test_reserved_zones_and_unrestricted_time_sets(self):
        terminal = self.w.gate
        self.assertEqual(
            ebkn_access.time_sets(terminal, ebkn_access.UNRESTRICTED), [0, 1, 1, 1, 1]
        )
        zones = {z.number: z for z in EbknAccessZone.objects.filter(terminal=terminal)}
        self.assertEqual(zones[0].sections, ANY)
        self.assertEqual(zones[1].sections, NEVER)
        self.assertTrue(zones[0].reserved and zones[1].reserved)

    def test_identical_patterns_share_a_stable_number(self):
        terminal = self.w.gate
        first = ebkn_access.time_sets(terminal, OFFICE)
        second = ebkn_access.time_sets(terminal, OFFICE)
        self.assertEqual(first, second)
        self.assertEqual(first[1:], [1, 1, 1, 1])
        self.assertGreaterEqual(first[0], 2)

    def test_two_windows_a_day_use_two_zones(self):
        split = week(mon=[(420, 720), (780, 1140)], tue=[(420, 1140)])
        sets = ebkn_access.time_sets(self.w.gate, split)
        self.assertEqual(len({sets[0], sets[1]}), 2)
        self.assertEqual(sets[2:], [1, 1, 1])
        second = EbknAccessZone.objects.get(terminal=self.w.gate, number=sets[1])
        # Monday's second window; Tuesday has only one, so slot 2 is closed.
        self.assertEqual(second.sections[1], [780, 1139])
        self.assertEqual(second.sections[2], [0, 0])

    def test_released_numbers_are_reused(self):
        terminal = self.w.gate
        number = ebkn_access.time_sets(terminal, OFFICE)[0]
        ebkn_access.release_unused(terminal)  # no user state refers to it
        self.assertFalse(
            EbknAccessZone.objects.get(terminal=terminal, number=number).in_use
        )
        other = ebkn_access.time_sets(terminal, week(sun=[(60, 120)]))[0]
        self.assertEqual(other, number)
        reused = EbknAccessZone.objects.get(terminal=terminal, number=number)
        self.assertTrue(reused.in_use)
        self.assertFalse(reused.pushed)

    def test_more_than_48_patterns_raise(self):
        # Start at 1: a one-minute window at 00:00 encodes as "0, 0", which
        # is the terminal's closed section (the reserved "never" zone).
        for n in range(1, 49):
            ebkn_access.time_sets(self.w.gate, week(mon=[(n, n + 1)]))
        with self.assertRaises(ebkn_access.ZoneLimit):
            ebkn_access.time_sets(self.w.gate, week(mon=[(100, 101)]))

    def test_date_encoding(self):
        self.assertEqual(
            ebkn_access.encode_date(date(2026, 12, 3)), (26 << 16) + (12 << 8) + 3
        )
        self.assertEqual(ebkn_access.encode_date(date(2000, 1, 1)), 257)


def respond(fail_zones=False):
    def responder(message):
        if message.name == "SetAccessTimeZone" and fail_zones:
            return {"Result": "Fail"}
        return {"Result": "OK"}

    return responder


@patch("biometric.access.today", return_value=TODAY)
class PushTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = AccessWorld("psh")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        EbknUserSync.objects.all().delete()
        self.gw = gateway.Gateway()

    def online(self, responder=None):
        return ScriptedTerminal(
            self.gw, self.w.gate.pk, "psh-GATE", responder or respond()
        )

    def drain(self):
        async def go():
            return await sync.drain(self.gw, self.w.gate.pk)

        return async_to_sync(go)()

    def user_message(self, term, user_id="1"):
        return [
            m
            for m in term.requests("SetUserData")
            if m.fields.get("UserID") == user_id and m.fields.get("Type") == "Set"
        ][-1]

    def test_unrestricted_user_gets_any_time(self, _today):
        term = self.online()
        sync.mark_dirty(self.w.gate, "1", self.w.lan)
        self.drain()
        fields = self.user_message(term).fields
        self.assertEqual(
            [fields[f"TimeSet{i}"] for i in range(1, 6)], ["0", "1", "1", "1", "1"]
        )
        self.assertEqual(fields["UserPeriod_Used"], "No")

    def test_zones_are_pushed_before_the_user(self, _today):
        assign(
            make_level(
                "Gate",
                make_schedule(company=self.w.company),
                [self.w.gate],
                self.w.company,
            ),
            employee=self.w.lan,
        )
        term = self.online()
        sync.mark_dirty(self.w.gate, "1", self.w.lan)
        self.drain()
        names = [m.name for m in term.requests()]
        first_user = names.index("SetUserData")
        zone_numbers = [
            int(m.fields["TimeZoneNo"]) for m in term.requests("SetAccessTimeZone")
        ]
        self.assertTrue(set(zone_numbers) >= {1}, zone_numbers)
        self.assertTrue(
            all(i < first_user for i, n in enumerate(names) if n == "SetAccessTimeZone")
        )
        fields = self.user_message(term).fields
        office_zone = int(fields["TimeSet1"])
        self.assertIn(office_zone, zone_numbers)
        self.assertEqual([fields[f"TimeSet{i}"] for i in range(2, 6)], ["1"] * 4)
        state = EbknUserState.objects.get(
            mapping=self.w.mappings[(self.w.gate.pk, self.w.lan.pk)]
        )
        self.assertEqual(state.time_sets, [office_zone, 1, 1, 1, 1])
        self.assertFalse(EbknUserSync.objects.exists())
        # A second drain does not push the zones again.
        sync.mark_dirty(self.w.gate, "1", self.w.lan)
        before = len(term.requests("SetAccessTimeZone"))
        self.drain()
        self.assertEqual(len(term.requests("SetAccessTimeZone")), before)

    def test_a_refused_zone_keeps_the_user_queued(self, _today):
        assign(
            make_level(
                "Gate",
                make_schedule(company=self.w.company),
                [self.w.gate],
                self.w.company,
            ),
            employee=self.w.lan,
        )
        term = self.online(respond(fail_zones=True))
        sync.mark_dirty(self.w.gate, "1", self.w.lan)
        sync.mark_dirty(self.w.gate, "2", self.w.minh)  # unrestricted: needs zones 0/1
        self.drain()
        self.assertEqual(term.requests("SetUserData"), [])
        row = EbknUserSync.objects.get(terminal=self.w.gate, user_id="1")
        self.assertIn("SetAccessTimeZone", row.last_error)
        self.assertTrue(
            EbknAccessZone.objects.filter(terminal=self.w.gate)
            .exclude(last_error="")
            .exists()
        )

    def test_validity_dates_are_sent_once_switched_on(self, _today):
        set_work_dates(self.w.lan, date(2025, 1, 6), date(2026, 12, 31))
        term = self.online()
        sync.mark_dirty(self.w.gate, "1", self.w.lan)
        self.drain()
        self.assertEqual(self.user_message(term).fields["UserPeriod_Used"], "No")

        AccessControlSetting.objects.create(
            company_id=self.w.company, validity_enabled=True
        )
        sync.mark_dirty(self.w.gate, "1", self.w.lan)
        self.drain()
        fields = self.user_message(term).fields
        self.assertEqual(fields["UserPeriod_Used"], "Yes")
        self.assertEqual(
            fields["UserPeriod_Start"], str(ebkn_access.encode_date(date(2025, 1, 6)))
        )
        self.assertEqual(
            fields["UserPeriod_End"], str(ebkn_access.encode_date(date(2026, 12, 31)))
        )
        state = EbknUserState.objects.get(
            mapping=self.w.mappings[(self.w.gate.pk, self.w.lan.pk)]
        )
        self.assertEqual(
            state.period, {"used": True, "from": "2025-01-06", "to": "2026-12-31"}
        )

    def test_open_sides_use_the_far_dates(self, _today):
        AccessControlSetting.objects.create(
            company_id=self.w.company, validity_enabled=True
        )
        set_work_dates(self.w.lan, None, None)
        AccessValidityOverride.objects.create(
            employee=self.w.lan, valid_to=date(2027, 1, 31)
        )
        term = self.online()
        sync.mark_dirty(self.w.gate, "1", self.w.lan)
        self.drain()
        fields = self.user_message(term).fields
        self.assertEqual(fields["UserPeriod_Used"], "Yes")
        self.assertEqual(
            fields["UserPeriod_Start"], str(ebkn_access.encode_date(date(2000, 1, 1)))
        )
        self.assertEqual(
            fields["UserPeriod_End"], str(ebkn_access.encode_date(date(2027, 1, 31)))
        )


class RefusedScanTests(EbknLogTestBase):
    def test_an_invalid_tz_scan_is_kept_but_never_attendance(self):
        self.punch(local(DAY, 21, 0), log_id="91", action="InvalidTZ")
        log = EbknLog.objects.get(log_id="91")
        self.assertFalse(log.applied)
        self.assertIn("InvalidTZ", log.apply_error)
        self.assertFalse(self.activities().exists())
