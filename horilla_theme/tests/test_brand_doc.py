"""horilla_theme/BRAND.md stays in step with horilla_theme/brand.py (spec 001-ui-style US3)."""

import re
from pathlib import Path

from django.test import SimpleTestCase

from horilla_theme import brand

DOC = Path(brand.__file__).with_name("BRAND.md")


class BrandDocTests(SimpleTestCase):
    def setUp(self):
        self.text = DOC.read_text(encoding="utf-8")

    def test_scales_table_matches_palette(self):
        rows = re.findall(
            r"^\|\s*(\d{2,3})\s*\|\s*`(#[0-9a-f]{6})`[^|]*\|\s*`(#[0-9a-f]{6})`[^|]*\|"
            r"\s*`(#[0-9a-f]{6})`",
            self.text,
            re.M,
        )
        self.assertEqual(len(rows), 11)
        for step, primary, accent, neutral in rows:
            step = int(step)
            with self.subTest(step=step):
                self.assertEqual(primary, brand.PALETTE["primary"][step])
                self.assertEqual(accent, brand.PALETTE["accent"][step])
                self.assertEqual(neutral, brand.PALETTE["neutral"][step])

    def test_every_chart_and_role_colour_is_documented(self):
        documented = set(re.findall(r"#[0-9a-f]{6}", self.text))
        colours = {
            *brand.CHART_SERIES,
            *brand.CHART_SERIES_DARK,
            *brand.CHART_STATUS.values(),
            *brand.CHART_STATUS_DARK.values(),
        }
        for _role, fg, bg, _minimum in brand.LIGHT_ROLES + brand.DARK_ROLES:
            colours |= {fg, bg}
        colours -= {"#ffffff"}
        self.assertEqual(sorted(colours - documented), [])

    def test_names_the_brand(self):
        self.assertIn(brand.BRAND_NAME, self.text)
        self.assertIn(brand.BOT_LABEL, self.text)
