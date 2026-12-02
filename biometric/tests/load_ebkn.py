"""
Load sanity for the EBKN gateway (specs/002-ebkn-faceid T038, SC-001/SC-009).

Not part of the normal suite (the file name does not match test*.py). Run it
on purpose, with the owner's consent, since it loads the machine:

    python manage.py test biometric.tests.load_ebkn --keepdb --noinput

20 simulated terminals each send one recognition a second for 60 seconds to
a real gateway on localhost. For every recognition it measures the time from
sending to attendance applied, and checks the 99th percentile is within
10 s. A thermal guard stops the run early at EBKN_LOAD_MAX_C (default 85 °C).
"""

import asyncio
import glob
import os
import statistics
import tempfile
import time as clock
from datetime import datetime, time, timedelta
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.test import TestCase, override_settings
from django.utils import timezone

from base.models import EmployeeShift, EmployeeShiftDay, EmployeeShiftSchedule
from biometric.ebkn import gateway, logs
from biometric.ebkn.simulator import Simulator
from biometric.models import BiometricEmployees, EbknLog, EbknTerminal
from horilla.testkit.factories import make_company, make_employee

from .ebkn_fixtures import make_terminal

TERMINALS = int(os.environ.get("EBKN_LOAD_TERMINALS", 20))
SECONDS = int(os.environ.get("EBKN_LOAD_SECONDS", 60))
HOT_C = int(os.environ.get("EBKN_LOAD_MAX_C", 85))


def cpu_temperature():
    readings = []
    for path in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        try:
            with open(path, encoding="ascii") as handle:
                readings.append(int(handle.read().strip()) / 1000)
        except (OSError, ValueError):
            continue
    return max(readings) if readings else None


@override_settings(REDIS_URL=None, TIME_ZONE="Asia/Ho_Chi_Minh")
class GatewayLoadCheck(TestCase):
    @classmethod
    def setUpTestData(cls):
        company = make_company("Load Ltd")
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
        cls.terminals = []
        for index in range(TERMINALS):
            terminal = make_terminal(f"LOAD-{index:02d}", state="approved")
            employee = make_employee(
                company=company, email=f"load{index}@ebkn.test", shift=shift
            )
            BiometricEmployees.objects.create(
                device_id=terminal.device, user_id=str(index + 1), employee_id=employee
            )
            cls.terminals.append(terminal)

    def test_twenty_terminals_one_punch_a_second(self):
        heartbeat = tempfile.NamedTemporaryFile(prefix="fhui-ebkn-hb-", delete=False)
        heartbeat.close()
        self.addCleanup(os.unlink, heartbeat.name)

        sent_at = {}  # (terminal pk, log id) -> monotonic send time
        latencies = []
        real_apply = logs.apply_log

        def timed_apply(log_pk):
            result = real_apply(log_pk)
            log = EbknLog.objects.get(pk=log_pk)
            started = sent_at.get((log.terminal_id, log.log_id))
            if started is not None:
                latencies.append(clock.monotonic() - started)
            return result

        report = {"stopped_hot": None, "temp_start": cpu_temperature(), "temp_max": 0}

        async def scenario():
            gw = gateway.Gateway()
            stop, ready = asyncio.Event(), asyncio.Event()
            server = asyncio.create_task(
                gw.serve(host="127.0.0.1", port=0, stop=stop, ready=ready)
            )
            await ready.wait()
            url = f"ws://127.0.0.1:{gw.port}/"
            sims = []
            for terminal in self.terminals:
                sim = Simulator(url, terminal.serial_no)
                await sim.connect()
                await sim.register()
                sims.append((terminal, sim))
            # Register leaves them pending; approve all again, then log in.
            await gateway.db(
                EbknTerminal.objects.filter(serial_no__startswith="LOAD-").update,
                state="approved",
            )
            for _terminal, sim in sims:
                assert await sim.login() == "OK"

            hot = asyncio.Event()

            async def thermal_guard():
                while not hot.is_set():
                    temp = cpu_temperature()
                    if temp is not None:
                        report["temp_max"] = max(report["temp_max"], temp)
                        if temp >= HOT_C:
                            report["stopped_hot"] = temp
                            hot.set()
                    await asyncio.sleep(2)

            guard = asyncio.create_task(thermal_guard())
            base_day = timezone.localdate() - timedelta(days=1)

            async def terminal_loop(terminal, sim):
                user_id = str(self.terminals.index(terminal) + 1)
                for second in range(SECONDS):
                    if hot.is_set():
                        return
                    tick = clock.monotonic()
                    when = timezone.make_aware(
                        datetime.combine(base_day, time(8))
                        + timedelta(seconds=second * 30)
                    )
                    log_id = second + 1
                    sent_at[(terminal.pk, str(log_id))] = clock.monotonic()
                    stat = "Duty On" if second % 2 == 0 else "Duty Off"
                    await sim.punch(user_id, when, log_id=log_id, stat=stat)
                    await asyncio.sleep(max(0, 1 - (clock.monotonic() - tick)))

            await asyncio.gather(*(terminal_loop(t, s) for t, s in sims))
            hot.set()
            await guard
            for _terminal, sim in sims:
                await sim.close()
            stop.set()
            await server
            while gw._tasks:
                await asyncio.gather(*list(gw._tasks), return_exceptions=True)

        with patch("biometric.ebkn.gateway.HEARTBEAT_FILE", heartbeat.name), patch(
            "biometric.ebkn.logs.apply_log", side_effect=timed_apply
        ), patch("biometric.ebkn.wake.wake", lambda: None):
            started = clock.monotonic()
            async_to_sync(scenario)()
            elapsed = clock.monotonic() - started

        latencies.sort()
        p50 = statistics.median(latencies) if latencies else None
        p99 = latencies[int(len(latencies) * 0.99) - 1] if latencies else None
        stored = EbknLog.objects.filter(terminal__serial_no__startswith="LOAD-").count()
        applied = EbknLog.objects.filter(
            terminal__serial_no__startswith="LOAD-", applied=True
        ).count()
        print(
            "\nEBKN load: terminals=%s seconds=%s elapsed=%.1fs stored=%s applied=%s "
            "p50=%.3fs p99=%.3fs max=%.3fs temp_start=%s temp_max=%s stopped_hot=%s"
            % (
                TERMINALS,
                SECONDS,
                elapsed,
                stored,
                applied,
                p50 or 0,
                p99 or 0,
                latencies[-1] if latencies else 0,
                report["temp_start"],
                report["temp_max"],
                report["stopped_hot"],
            )
        )
        self.assertIsNone(report["stopped_hot"], "stopped early: CPU too hot")
        self.assertEqual(stored, TERMINALS * SECONDS)
        self.assertLessEqual(p99, 10.0)  # SC-001
