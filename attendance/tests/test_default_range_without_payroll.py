"""The monthly summary's date range with Payroll switched off (HORILLA_DISABLED_APPS)."""

from datetime import date, timedelta
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from attendance.methods import default_range
from payroll.models.payroll_batch import PayPeriodSettings
from payroll.models.payroll_batch import _ordinal as payroll_ordinal

NO_PAYROLL = mock.patch.object(default_range, "_payroll_installed", return_value=False)


class DefaultRangeWithoutPayrollTests(SimpleTestCase):
    def test_cycle_matches_payroll_pay_period_for_every_start_day(self):
        # Every start day across two years, leap February and year ends included:
        # without Payroll the cycle is worked out here and must agree with it.
        days = [date(2023, 12, 1) + timedelta(days=n) for n in range(0, 800, 3)]
        for start_day in range(1, default_range.LAST_DAY + 1):
            for today in days:
                expected = PayPeriodSettings(cycle_start_day=start_day).period_for(
                    today
                )
                with NO_PAYROLL:
                    got = default_range._cycle(start_day, today)
                self.assertEqual(got, expected, (start_day, today))

    def test_ordinal_matches_payroll(self):
        for day in range(1, 32):
            with NO_PAYROLL:
                self.assertEqual(default_range._ordinal(day), payroll_ordinal(day))

    def test_pay_period_mode_falls_back_to_this_month(self):
        today = date(2024, 2, 20)
        with NO_PAYROLL:
            got = default_range.range_for(default_range.PAY_PERIOD, today)
        self.assertEqual(got, (date(2024, 2, 1), date(2024, 2, 29)))

    def test_choices_leave_out_pay_period(self):
        request = RequestFactory().get("/")
        request.user = mock.Mock(employee_get=None)
        with NO_PAYROLL:
            keys = [c["key"] for c in default_range.choices(request)]
        self.assertEqual(
            keys,
            [default_range.MONTH, default_range.PREVIOUS_MONTH, default_range.CUSTOM],
        )
