"""horilla_theme.brand: the WCAG contrast helper and the brand constants."""

from django.test import SimpleTestCase

from horilla_theme import brand


class ContrastRatioTests(SimpleTestCase):
    def test_black_on_white_is_21(self):
        self.assertAlmostEqual(brand.contrast_ratio("#000000", "#ffffff"), 21.0, 2)

    def test_order_does_not_matter(self):
        self.assertAlmostEqual(
            brand.contrast_ratio("#4661dd", "#ffffff"),
            brand.contrast_ratio("#ffffff", "#4661dd"),
        )

    def test_known_palette_pairs(self):
        self.assertAlmostEqual(brand.contrast_ratio("#4661dd", "#ffffff"), 5.23, 2)
        self.assertAlmostEqual(brand.contrast_ratio("#5271ff", "#ffffff"), 4.07, 2)

    def test_short_hex(self):
        self.assertAlmostEqual(brand.contrast_ratio("#fff", "#000"), 21.0, 2)


class BrandConstantsTests(SimpleTestCase):
    def test_brand_name(self):
        self.assertEqual(brand.BRAND_NAME, "Canopi")

    def test_logo_colours_anchor_the_scales(self):
        self.assertEqual(brand.PALETTE["primary"][500], "#5271ff")
        self.assertEqual(brand.PALETTE["accent"][500], "#77f2a1")
        self.assertEqual(brand.PALETTE["neutral"][950], "#01071d")

    def test_theme_has_every_colour_field(self):
        from horilla_theme.models import HorillaColorTheme

        colour_fields = {
            f.name
            for f in HorillaColorTheme._meta.get_fields()
            if f.name.split("_")[0] in {"primary", "dark", "secondary"}
        }
        self.assertEqual(set(brand.CANOPI_THEME), colour_fields)
