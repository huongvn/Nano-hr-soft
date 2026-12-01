"""Exported report files carry the Canopi brand, not Horilla (spec 001-ui-style FR-003).

Email subjects and bodies built from literals in report/delivery.py and
report/async_export.py are covered by horilla_theme.tests.test_brand_guard's Python
scan. This file checks what ends up inside a generated workbook.
"""

import io

from django.test import SimpleTestCase
from openpyxl import load_workbook

from report.export import export_xlsx

PAYLOAD = {
    "slug": "headcount",
    "period": {},
    "kpis": [],
    "table": {
        "columns": [
            {"key": "department", "label": "Department"},
            {"key": "headcount", "label": "Headcount"},
        ],
        "rows": [{"department": "Ops", "headcount": 3}],
    },
    "charts": [],
}


class WorkbookBrandTests(SimpleTestCase):
    def _workbook(self, payload=None, meta=None):
        response = export_xlsx(dict(payload or PAYLOAD), meta=meta)
        return load_workbook(io.BytesIO(response.content))

    def test_metadata_defaults_to_canopi(self):
        props = self._workbook().properties
        # creator is the company name when one resolves ("All companies" here).
        self.assertNotRegex(props.creator or "", r"(?i)horilla")
        self.assertEqual(props.title, "Canopi Report")

    def test_no_horilla_anywhere_in_cells_or_footers(self):
        wb = self._workbook()
        texts = []
        for ws in wb.worksheets:
            texts.append(ws.oddFooter.left.text or "")
            for row in ws.iter_rows(values_only=True):
                texts.extend(str(v) for v in row if isinstance(v, str))
        joined = "\n".join(texts)
        self.assertNotRegex(joined, r"(?i)horilla")
        self.assertIn("Canopi", joined)
