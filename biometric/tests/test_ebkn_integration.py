"""
The real gateway on a real socket, driven by the simulator (T036).

Gateway and simulator share one event loop on localhost, and the database
work runs through the test's transaction, so nothing leaks out of the test.
"""

import asyncio
import os
import tempfile
from datetime import datetime, time, timedelta
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase, override_settings
from django.utils import timezone

from attendance.models import AttendanceActivity
from base.models import EmployeeShift, EmployeeShiftDay, EmployeeShiftSchedule
from biometric.ebkn import gateway
from biometric.ebkn.gateway import db
from biometric.ebkn.simulator import Simulator
from biometric.models import (
    BiometricEmployees,
    EbknLog,
    EbknTerminal,
    EbknUnknownAttempt,
)
from horilla.testkit.factories import make_company, make_employee

from .ebkn_fixtures import make_terminal


async def until(check, timeout=10.0):
    """Wait until the (sync, ORM) check passes."""
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        if await db(check):
            return True
        if asyncio.get_running_loop().time() > deadline:
            return False
        await asyncio.sleep(0.1)


@override_settings(REDIS_URL=None, TIME_ZONE="Asia/Ho_Chi_Minh")
class GatewayIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        company = make_company("Integration Ltd")
        shift = EmployeeShift.objects.create(employee_shift="Day")
        shift.company_id.add(company)
        for day in EmployeeShiftDay.objects.all():
            EmployeeShiftSchedule.objects.create(
                shift_id=shift,
                day=day,
                start_time=time(8),
                end_time=time(17),
                minimum_working_hour="08:00",
            )
        cls.employee = make_employee(
            company=company, email="int@ebkn.test", first_name="Lan", shift=shift
        )

    def setUp(self):
        heartbeat = tempfile.NamedTemporaryFile(prefix="fhui-ebkn-hb-", delete=False)
        heartbeat.close()
        self.addCleanup(os.unlink, heartbeat.name)
        for target, value in (
            ("biometric.ebkn.gateway.HEARTBEAT_FILE", heartbeat.name),
            ("biometric.ebkn.gateway.POLL_SECONDS", 0.2),
            ("biometric.ebkn.wake.wake", lambda: None),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_scenario(self, scenario):
        async def go():
            gw = gateway.Gateway()
            stop, ready = asyncio.Event(), asyncio.Event()
            server = asyncio.create_task(
                gw.serve(host="127.0.0.1", port=0, stop=stop, ready=ready)
            )
            await ready.wait()
            try:
                await scenario(gw, f"ws://127.0.0.1:{gw.port}/")
            finally:
                stop.set()
                await server
                while gw._tasks:
                    await asyncio.gather(*list(gw._tasks), return_exceptions=True)

        async_to_sync(go)()

    def test_unknown_serial_is_refused_and_listed(self):
        async def scenario(gw, url):
            sim = Simulator(url, "NEW-1")
            await sim.connect()
            self.assertEqual(await sim.register(), "Fail")
            await sim.close()

        self.run_scenario(scenario)
        self.assertTrue(EbknUnknownAttempt.objects.filter(serial_no="NEW-1").exists())

    def test_register_approve_punch_offline_burst_and_block(self):
        terminal = make_terminal("SIM-1")
        BiometricEmployees.objects.create(
            device_id=terminal.device, user_id="1001", employee_id=self.employee
        )
        day = timezone.localdate() - timedelta(days=1)
        moment = timezone.make_aware(datetime.combine(day, time(8, 1)))

        async def scenario(gw, url):
            sim = Simulator(url, "SIM-1")
            await sim.connect()
            self.assertEqual(await sim.register(), "OK")
            self.assertEqual(await sim.login(), "FailAccessDenied")
            # Pending: a recognition is neither stored nor acknowledged.
            self.assertIsNone(await sim.punch("1001", moment, log_id=1))
            self.assertEqual(await db(EbknLog.objects.count), 0)

            # Approve in the app: the held socket is trusted without a new login.
            await db(
                EbknTerminal.objects.filter(pk=terminal.pk).update, state="approved"
            )
            gw.wake_event.set()
            self.assertTrue(await until(lambda: gw.by_terminal[terminal.pk].trusted))

            # The employee mapped earlier is pushed on approval (US3).
            self.assertTrue(await until(lambda: "1001" in sim.users))
            self.assertEqual(sim.users["1001"]["name"], "Lan Employee")

            started = asyncio.get_running_loop().time()
            self.assertEqual(await sim.punch("1001", moment, log_id=1), "OK")
            self.assertTrue(
                await until(
                    AttendanceActivity.objects.filter(employee_id=self.employee).exists
                )
            )
            self.assertLess(asyncio.get_running_loop().time() - started, 10)  # SC-001

            # Offline burst re-sent twice: each recorded once (SC-002).
            later = [moment + timedelta(hours=h) for h in (1, 2, 3)]
            for _ in range(2):
                for index, when in enumerate(later, start=2):
                    self.assertEqual(await sim.punch("1001", when, log_id=index), "OK")
            self.assertEqual(await db(EbknLog.objects.count), 4)

            # Block: the socket is closed at once.
            await db(
                EbknTerminal.objects.filter(pk=terminal.pk).update, state="blocked"
            )
            gw.wake_event.set()
            await asyncio.sleep(0.5)
            self.assertTrue(sim.closed)

        self.run_scenario(scenario)
        terminal.refresh_from_db()
        self.assertFalse(terminal.connected)

    def test_offline_edits_reach_the_terminal_after_reconnect(self):
        """C2 / SC-006: three edits while offline end in the app's state."""
        terminal = make_terminal("SIM-2", state="approved")
        mapping = BiometricEmployees.objects.create(
            device_id=terminal.device, user_id="2002", employee_id=self.employee
        )
        for name in ("One", "Two", "Three"):
            self.employee.employee_first_name = name
            self.employee.save()

        async def scenario(gw, url):
            sim = Simulator(url, "SIM-2")
            await sim.connect()
            await sim.register()
            await db(
                EbknTerminal.objects.filter(pk=terminal.pk).update, state="approved"
            )
            started = asyncio.get_running_loop().time()
            self.assertEqual(await sim.login(), "OK")
            self.assertTrue(
                await until(
                    lambda: sim.users.get("2002", {}).get("name") == "Three Employee"
                )
            )
            self.assertLess(asyncio.get_running_loop().time() - started, 300)
            set_requests = [
                m
                for m in sim.requests
                if m.name == "SetUserData" and m.get("Type") == "Set"
            ]
            self.assertEqual(len(set_requests), 1)

        self.run_scenario(scenario)
        self.assertTrue(mapping.ebkn_state.result == "synced")
