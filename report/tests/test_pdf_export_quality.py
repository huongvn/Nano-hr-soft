"""
Standard Report PDFs render names, charts and figures correctly
(specs/003-report-pdf-fixes, found by the 2026-12-02 test of all 18 reports).
"""

import contextlib
import io
from unittest.mock import patch

import fitz
import openpyxl
from django.test import TestCase

from report.export import export_pdf, export_xlsx

VIETNAMESE = "Nguyễn Văn Hưởng"


# -- helpers (T002) --------------------------------------------------------


def payload(**overrides):
    data = {
        "title": "Quality Test",
        "slug": "quality-test",
        "domain": "workforce",
        "period": {"from_date": "2026-11-01", "to_date": "2026-11-30"},
        "kpis": [{"label": "Headcount", "value": 2, "hint": "Active employees"}],
        "charts": [],
        "table": {
            "columns": [{"key": "name", "label": "Employee"}],
            "rows": [{"name": VIETNAMESE}, {"name": "José Núñez"}],
        },
    }
    data.update(overrides)
    return data


def pdf_doc(response):
    return fitz.open(stream=response.content, filetype="pdf")


def pdf_text(response):
    return "\n".join(page.get_text() for page in pdf_doc(response))


def pdf_fonts(response):
    return {font[3] for page in pdf_doc(response) for font in page.get_fonts()}


def xlsx_values(response):
    book = openpyxl.load_workbook(io.BytesIO(response.content))
    return [
        (cell.value, cell.number_format)
        for sheet in book.worksheets
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
    ]


@contextlib.contextmanager
def payroll_static_unavailable():
    """As on an install with payroll switched off: its static files are gone."""
    from django.contrib.staticfiles import finders

    real_find = finders.find

    def find(path, *args, **kwargs):
        if str(path).startswith("payroll/"):
            return [] if kwargs.get("find_all") or kwargs.get("all") else None
        return real_find(path, *args, **kwargs)

    with patch.object(finders, "find", side_effect=find) as patched:
        yield patched


def bar_chart(**overrides):
    chart = {
        "id": "by_department",
        "type": "bar",
        "title": "Attendance Records by Department",
        "categories": ["HR", "IT"],
        "series": [{"name": "Records", "data": [3, 5]}],
    }
    chart.update(overrides)
    return chart


# -- US1: names (FR-001, FR-002) -------------------------------------------


class PdfNamesTests(TestCase):
    def test_vietnamese_name_round_trips(self):
        text = pdf_text(export_pdf(payload(), filename="q.pdf", meta={}))
        self.assertIn(VIETNAMESE, text)
        self.assertIn("José Núñez", text)

    def test_names_do_not_depend_on_payroll(self):
        with payroll_static_unavailable() as find:
            response = export_pdf(payload(), filename="q.pdf", meta={})
        self.assertIn(VIETNAMESE, pdf_text(response))
        asked = [str(call.args[0]) for call in find.call_args_list if call.args]
        self.assertFalse([p for p in asked if p.startswith("payroll/")], asked)

    def test_the_bundled_face_is_embedded(self):
        fonts = pdf_fonts(export_pdf(payload(), filename="q.pdf", meta={}))
        self.assertTrue(
            any("DejaVuSans" in f and "Bold" not in f for f in fonts), fonts
        )
        self.assertTrue(any("DejaVuSans-Bold" in f for f in fonts), fonts)


# -- US2: charts (FR-003, FR-004, FR-005) ----------------------------------


class PdfChartTests(TestCase):
    def chart_page_drawings(self, response):
        doc = pdf_doc(response)
        return sum(len(page.get_drawings()) for page in doc)

    def test_charts_with_data_are_drawn_as_vectors(self):
        charts = [
            bar_chart(),
            bar_chart(id="trend", type="line", title="Trend"),
            bar_chart(id="split", type="donut", title="Split"),
        ]
        without = export_pdf(payload(), filename="q.pdf", meta={})
        with_charts = export_pdf(payload(charts=charts), filename="q.pdf", meta={})
        text = pdf_text(with_charts)
        self.assertNotIn("No data for the selected period", text)
        self.assertNotIn("could not be shown", text)
        self.assertIn("Attendance Records by Department", text)
        # Each chart adds its bars, lines and wedges as vector drawings.
        self.assertGreater(
            self.chart_page_drawings(with_charts),
            self.chart_page_drawings(without) + 10,
        )

    def test_never_needs_the_png_backend(self):
        with patch(
            "reportlab.graphics.renderPM.drawToFile", side_effect=RuntimeError("no PM")
        ):
            response = export_pdf(
                payload(charts=[bar_chart()]), filename="q.pdf", meta={}
            )
        self.assertNotIn("No data for the selected period", pdf_text(response))

    def test_a_chart_without_data_says_so(self):
        empty = bar_chart(series=[{"name": "Records", "data": []}])
        text = pdf_text(export_pdf(payload(charts=[empty]), filename="q.pdf", meta={}))
        self.assertIn("No data for the selected period", text)

    def test_a_failed_chart_is_not_reported_as_empty(self):
        with patch(
            "report.chart_render._bar_drawing", side_effect=RuntimeError("boom")
        ), self.assertLogs("report.chart_render", level="ERROR"):
            response = export_pdf(
                payload(charts=[bar_chart()]), filename="q.pdf", meta={}
            )
        self.assertEqual(response.status_code, 200)
        text = pdf_text(response)
        self.assertIn("This chart could not be shown", text)
        self.assertNotIn("No data for the selected period", text)


# -- US3: units, layout, period (FR-006, FR-007, FR-008) -------------------


class PdfFiguresAndLayoutTests(TestCase):
    def test_net_change_is_a_count_in_pdf_highlights_and_excel(self):
        kpis = [
            {"label": "Joiners", "value": 1, "hint": "In selected period"},
            {"label": "Net change", "value": 1, "hint": "Joiners − leavers"},
        ]
        text = pdf_text(export_pdf(payload(kpis=kpis), filename="q.pdf", meta={}))
        self.assertNotIn("$1.00", text)
        self.assertNotIn("1.00", text)
        values = xlsx_values(
            export_xlsx(payload(kpis=kpis), filename="q.xlsx", meta={})
        )
        net = [fmt for value, fmt in values if value == 1]
        self.assertTrue(net)
        self.assertFalse([fmt for fmt in net if "$" in fmt or "0.00" in fmt], net)

    def test_real_money_still_reads_as_money(self):
        kpis = [{"label": "Net pay", "value": 1000, "hint": ""}]
        text = pdf_text(export_pdf(payload(kpis=kpis), filename="q.pdf", meta={}))
        self.assertIn("1,000.00", text)

    def test_a_declared_unit_wins(self):
        kpis = [{"label": "Salary bands", "value": 4, "unit": "count", "hint": ""}]
        text = pdf_text(export_pdf(payload(kpis=kpis), filename="q.pdf", meta={}))
        self.assertNotIn("4.00", text)

    def test_kpi_table_stays_inside_the_page(self):
        # As in Attendance Summary: the first KPI has no note. xhtml2pdf
        # collapses a column that holds an empty cell, which squeezed Notes
        # to one word per line beside the table.
        kpis = [
            {"label": "Active headcount", "value": 2, "hint": ""},
            {
                "label": "Present employee-days",
                "value": 2,
                "hint": "Unique employee × day",
            },
            {"label": "OT hours", "value": 0.9, "hint": "Sum of overtime"},
        ]
        page = pdf_doc(export_pdf(payload(kpis=kpis), filename="q.pdf", meta={}))[0]
        words = {w[4]: w for w in page.get_text("words")}
        notes, value = words["Notes"], words["Value"]
        self.assertLessEqual(notes[2], page.rect.width - 15)
        # Notes has its own column, well right of Value (38% + 17% of the width).
        self.assertGreater(notes[0], page.rect.width * 0.5, (value, notes))
        # A note reads as one line, not one word per line.
        self.assertEqual(round(words["Sum"][1]), round(words["overtime"][1]))
        self.assertEqual(round(words["Unique"][1]), round(words["day"][1]))

    def test_an_empty_data_cell_keeps_its_column(self):
        table = {
            "columns": [
                {"key": "name", "label": "Employee"},
                {"key": "note", "label": "Remark"},
                {"key": "days", "label": "Days"},
            ],
            "rows": [
                {"name": VIETNAMESE, "note": "", "days": 0},
                {"name": "José Núñez", "note": "Sum of overtime", "days": 3},
            ],
        }
        page = pdf_doc(export_pdf(payload(table=table), filename="q.pdf", meta={}))[-1]
        words = {w[4]: w for w in page.get_text("words")}
        self.assertEqual(round(words["Sum"][1]), round(words["overtime"][1]))
        # A zero is a value, not an empty cell.
        self.assertIn("0", [w[4] for w in page.get_text("words")])

    def test_period_is_stated_once_in_the_header(self):
        period = {
            "from_date": "2026-11-01",
            "to_date": "2026-11-30",
            "preset": "this_month",
            "label": "2026-11-01 → 2026-11-30",
        }
        text = pdf_text(export_pdf(payload(period=period), filename="q.pdf", meta={}))
        header = [line for line in text.splitlines() if "Reporting period" in line]
        self.assertTrue(header, text[:400])
        self.assertEqual(header[0].count("2026-11-01"), 1, header[0])

    def test_a_distinct_preset_label_is_kept(self):
        period = {
            "from_date": "2026-06-01",
            "to_date": "2026-11-30",
            "preset": "last_90",
            "label": "Rolling 6 months",
        }
        text = pdf_text(export_pdf(payload(period=period), filename="q.pdf", meta={}))
        self.assertIn("Rolling 6 months", text)
