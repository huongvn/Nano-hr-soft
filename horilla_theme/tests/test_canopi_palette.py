"""
The Canopi palette is readable and actually applied (spec 001-ui-style US2,
FR-010…FR-014).
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from horilla_theme import brand

ROOT = Path(settings.BASE_DIR)


class PaletteContrastTests(SimpleTestCase):
    def test_every_light_role_meets_its_minimum(self):
        for role, fg, bg, minimum in brand.LIGHT_ROLES:
            with self.subTest(role=role):
                self.assertGreaterEqual(brand.contrast_ratio(fg, bg), minimum)

    def test_every_dark_role_meets_its_minimum(self):
        for role, fg, bg, minimum in brand.DARK_ROLES:
            with self.subTest(role=role):
                self.assertGreaterEqual(brand.contrast_ratio(fg, bg), minimum)

    def test_theme_is_anchored_on_the_logo(self):
        self.assertEqual(brand.CANOPI_THEME["primary_500"], "#5271ff")
        self.assertEqual(brand.CANOPI_THEME["dark_600"], "#01071d")

    def test_mint_and_logo_blue_are_never_text_on_white(self):
        never_text = {brand.PALETTE["primary"][500]} | {
            brand.PALETTE["accent"][step]
            for step in brand.PALETTE["accent"]
            if step <= 700
        }
        for role, fg, bg, minimum in brand.LIGHT_ROLES:
            if bg.lower() == "#ffffff" and minimum >= 4.5:
                with self.subTest(role=role):
                    self.assertNotIn(fg.lower(), never_text)

    def test_primary_button_and_link_colour(self):
        theme = brand.CANOPI_THEME
        self.assertGreaterEqual(
            brand.contrast_ratio("#ffffff", theme["primary_600"]), 4.5
        )
        self.assertGreaterEqual(
            brand.contrast_ratio(theme["primary_500"], "#ffffff"), 3.0
        )

    def test_chart_series_are_distinct(self):
        self.assertEqual(len(set(brand.CHART_SERIES)), len(brand.CHART_SERIES))

    def test_chart_series_meet_non_text_contrast_on_white(self):
        for colour in [*brand.CHART_SERIES, *brand.CHART_STATUS.values()]:
            with self.subTest(colour=colour):
                self.assertGreaterEqual(brand.contrast_ratio(colour, "#ffffff"), 3.0)

    def test_dark_chart_series_meet_non_text_contrast_on_dark_card(self):
        self.assertEqual(len(brand.CHART_SERIES_DARK), len(brand.CHART_SERIES))
        self.assertEqual(len(set(brand.CHART_SERIES_DARK)), len(brand.CHART_SERIES))
        for colour in [*brand.CHART_SERIES_DARK, *brand.CHART_STATUS_DARK.values()]:
            with self.subTest(colour=colour):
                self.assertGreaterEqual(brand.contrast_ratio(colour, "#151d3b"), 3.0)


# Shipped places where colour literals live (research R5).
_SCANNED_SUFFIXES = {".css", ".html", ".js", ".py"}
_SKIP_DIRS = {
    ".git",
    "node_modules",
    "migrations",
    "tests",
    "staticfiles",
    "specs",
    "canopi-logo",
    "vendor",
    "media",
    "__pycache__",
    "locale",
}
# Files allowed to keep the coral values: the selectable "Coral Red Theme" data and
# the old->new mapping itself.
_ALLOWED = {"horilla_theme/models.py", "horilla_theme/brand.py"}
_LEGACY = re.compile(
    "|".join(re.escape(k) for k in brand.LEGACY_TO_CANOPI) + r"|\b229,\s*79,\s*56\b",
    re.I,
)


def legacy_colour_hits():
    hits = []
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel.parts):
            continue
        if not path.is_file() or path.suffix not in _SCANNED_SUFFIXES:
            continue
        posix = rel.as_posix()
        if posix in _ALLOWED or posix.startswith("static/build/js/"):
            continue
        if path.suffix == ".js" and posix.endswith(".min.js"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in _LEGACY.finditer(text):
            lineno = text.count("\n", 0, match.start()) + 1
            hits.append(f"{posix}:{lineno}: {match.group(0)}")
    return hits


class LegacyColourScanTests(SimpleTestCase):
    """No Horilla coral left in shipped CSS, templates, JS or Python (FR-011)."""

    def test_no_legacy_coral(self):
        hits = legacy_colour_hits()
        self.assertEqual(
            hits, [], f"{len(hits)} legacy coral literals:\n" + "\n".join(hits[:60])
        )

    def test_coral_theme_stays_selectable(self):
        from horilla_theme.models import THEMES_DATA

        names = [t["name"] for t in THEMES_DATA]
        self.assertEqual(names[0], "Canopi")
        self.assertIn("Coral Red Theme", names)
        defaults = [t["name"] for t in THEMES_DATA if t.get("is_default")]
        self.assertEqual(defaults, ["Canopi"])


class ChartColoursInBaseTemplateTests(SimpleTestCase):
    """window.CANOPI_CHART in index.html mirrors brand.py (dashboards read it)."""

    def test_index_html_matches_brand(self):
        html = (ROOT / "horilla_theme/templates/index.html").read_text()
        for colour in [
            *brand.CHART_SERIES,
            *brand.CHART_SERIES_DARK,
            *brand.CHART_STATUS.values(),
            *brand.CHART_STATUS_DARK.values(),
        ]:
            with self.subTest(colour=colour):
                self.assertIn(f'"{colour}"', html)

    def test_dashboards_use_the_shared_palette(self):
        for rel in (
            "templates/dashboard.html",
            "employee/templates/employee/dashboard.html",
            "attendance/templates/attendance/dashboard.html",
            "leave/templates/leave/dashboard.html",
        ):
            with self.subTest(template=rel):
                self.assertIn("CANOPI_CHART", (ROOT / rel).read_text())
