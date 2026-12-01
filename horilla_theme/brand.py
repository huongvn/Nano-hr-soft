"""
The Canopi brand: product name and colour palette, in one importable place.

Human-readable reference (which colour or logo for which job): horilla_theme/BRAND.md.
Keep the two in step; horilla_theme/tests/test_brand_doc.py checks them.

Imported by settings-free code (context processors, report exports, tests, the theme
data and its migration), so it must not import Django models.

Values come from specs/001-ui-style/palette.md and data-model.md. The palette is
derived from the logo mark (navy #01071d, blue #5271ff, mint #77f2a1). Tints are mixed
with white and shades with the logo navy.
"""

BRAND_NAME = "Canopi"

# The system user that sends scheduled notifications. Its stored username keeps the
# old name (FR-017: scheduler code looks it up by it); only the label shown changes.
BOT_USERNAME = "Horilla Bot"
BOT_LABEL = f"{BRAND_NAME} Bot"
BOT_AVATAR_URL = "https://ui-avatars.com/api/?name=Canopi+Bot&background=random"

PALETTE = {
    "primary": {
        50: "#f5f6ff",
        100: "#eaeeff",
        200: "#d4dcff",
        300: "#b1bfff",
        400: "#8299ff",
        500: "#5271ff",  # logo blue
        600: "#4661dd",
        700: "#3a51bb",
        800: "#2e4199",
        900: "#202f73",
        950: "#131e4f",
    },
    "accent": {
        50: "#f7fef9",
        100: "#effdf4",
        200: "#ddfce8",
        300: "#c2f9d5",
        400: "#9df6bb",
        500: "#77f2a1",  # logo mint
        600: "#65cf8d",
        700: "#54ab79",
        800: "#428866",
        900: "#2e604f",
        950: "#1b3b3a",
    },
    "neutral": {
        50: "#f7f8fa",
        100: "#f1f2f6",
        200: "#e4e6ec",
        300: "#cfd2de",
        400: "#8a91ab",
        500: "#5b6483",
        600: "#4b526c",
        700: "#383e51",
        800: "#262936",
        900: "#1a2036",
        950: "#01071d",  # logo navy
    },
}

# (role, foreground, background, minimum ratio). 4.5 = text, 3.0 = UI boundary/focus.
LIGHT_ROLES = [
    ("body text", "#1a2036", "#f7f8fa", 4.5),
    ("muted text on card", "#5b6483", "#ffffff", 4.5),
    ("muted text on page", "#5b6483", "#f7f8fa", 4.5),
    ("control border", "#8a91ab", "#ffffff", 3.0),
    ("primary button label", "#ffffff", "#4661dd", 4.5),
    ("link", "#4661dd", "#ffffff", 4.5),
    ("focus ring / active nav", "#5271ff", "#ffffff", 3.0),
    ("success text", "#2e604f", "#ffffff", 4.5),
    ("approved badge", "#01071d", "#77f2a1", 4.5),
    ("warning text", "#a14a06", "#ffffff", 4.5),
    ("pending badge", "#01071d", "#fbbf24", 4.5),
    ("danger button label", "#ffffff", "#d22b2b", 4.5),
    ("rejected badge text", "#b42323", "#fdeeee", 4.5),
]

DARK_ROLES = [
    ("body text", "#e7eaf4", "#0f1631", 4.5),
    ("body text on page", "#e7eaf4", "#01071d", 4.5),
    ("muted text", "#a3aac2", "#0f1631", 4.5),
    ("control border", "#68708f", "#0f1631", 3.0),
    ("primary button label", "#01071d", "#8299ff", 4.5),
    ("link", "#8299ff", "#0f1631", 4.5),
    ("success", "#77f2a1", "#0f1631", 4.5),
    ("warning", "#fbbf24", "#0f1631", 4.5),
    ("danger", "#f87171", "#0f1631", 4.5),
    ("logo ring (dark variant)", "#e7eaf4", "#0f1631", 3.0),
]

# HorillaColorTheme field values for the "Canopi" theme (data-model.md).
CANOPI_THEME = {
    "primary_50": "#f5f6ff",
    "primary_100": "#eaeeff",
    "primary_200": "#d4dcff",
    "primary_300": "#b1bfff",
    "primary_400": "#8299ff",
    "primary_500": "#5271ff",
    "primary_600": "#4661dd",
    "primary_700": "#3a51bb",
    "primary_800": "#2e4199",
    "primary_900": "#202f73",
    "dark_50": "#e4e6ec",
    "dark_100": "#8a91ab",
    "dark_200": "#5b6483",
    "dark_300": "#383e51",
    "dark_400": "#4b526c",
    "dark_500": "#1a2036",
    "dark_600": "#01071d",
    "secondary_50": "#f7f8fa",
    "secondary_100": "#f1f2f6",
    "secondary_200": "#e4e6ec",
    "secondary_300": "#cfd2de",
    "secondary_400": "#b1bfff",
    "secondary_500": "#8299ff",
    "secondary_600": "#4661dd",
    "secondary_700": "#383e51",
    "secondary_800": "#262936",
    "secondary_900": "#1a2036",
}

# Old Horilla coral literals -> Canopi value of the same role (data-model.md).
# Keys are lower case; match case-insensitively.
LEGACY_TO_CANOPI = {
    "#e54f38": "#4661dd",
    "#ce4732": "#3a51bb",
    "#ac3b2a": "#2e4199",
    "#672419": "#202f73",
    "#f7c8c1": "#b1bfff",
    "#fbe5e1": "#d4dcff",
    "#fcedeb": "#eaeeff",
    "#fef6f5": "#f5f6ff",
    "#fff5f1": "#f5f6ff",
    "#501c14": "#383e51",
    "#190906": "#1a2036",
    # Near-coral variants of the brand colour found in shipped CSS/templates (hue 5.5-13.5,
    # mapped to the blue step of nearest lightness). Semantic reds (errors, "clear
    # filters", avatar palettes) are deliberately not listed.
    "#3d1510": "#131e4f",
    "#4a2622": "#131e4f",
    "#6b1a10": "#202f73",
    "#6b3327": "#202f73",
    "#7a3b2c": "#202f73",
    "#8b3a2b": "#2e4199",
    "#a3301d": "#2e4199",
    "#b3321f": "#2e4199",
    "#b3331f": "#2e4199",
    "#b4412f": "#3a51bb",
    "#b53a27": "#2e4199",
    "#c73f2a": "#3a51bb",
    "#cc3f29": "#3a51bb",
    "#cf432e": "#3a51bb",
    "#d7391d": "#3a51bb",
    "#e34e38": "#4661dd",
    "#e54f37": "#4661dd",
    "#e54f39": "#4661dd",
    "#e5502f": "#4661dd",
    "#e8705e": "#5271ff",
    "#ea6e5a": "#5271ff",
    "#eb7968": "#5271ff",
    "#ee7a66": "#5271ff",
    "#f0c4bc": "#b1bfff",
    "#f0c9bc": "#b1bfff",
    "#f0c9c2": "#b1bfff",
    "#f3b9b0": "#b1bfff",
    "#f4b8b0": "#b1bfff",
    "#f5b5ab": "#b1bfff",
    "#f5c7bf": "#b1bfff",
    "#f87060": "#5271ff",
    "#fae2db": "#d4dcff",
    "#fc8578": "#8299ff",
    "#fceeea": "#eaeeff",
    "#fde0db": "#d4dcff",
    "#fde8e4": "#eaeeff",
    "#fdecea": "#eaeeff",
    "#fdeeeb": "#eaeeff",
    "#fdf1ef": "#eaeeff",
    "#fdf3f1": "#eaeeff",
    "#fdf7f6": "#f5f6ff",
    "#fef2f0": "#eaeeff",
    "#fef4f2": "#f5f6ff",
    "#ff6a53": "#5271ff",
    "#ff7a6b": "#8299ff",
    "#ffe5e1": "#eaeeff",
    "#fff1ef": "#eaeeff",
    "#fff5f3": "#f5f6ff",
    "#fff7f5": "#f5f6ff",
}

# Chart series order (palette.md "Charts"). Light series are at least 3:1 on white
# and dark series at least 3:1 on the dark card (#151d3b) (WCAG 1.4.11). Exports
# (Excel/PDF) are always on white and use the light series.
CHART_SERIES = [
    "#5271ff",
    "#428866",
    "#c2410c",
    "#2e4199",
    "#e0567a",
    "#5b6483",
    "#7c3aed",
    "#0e7490",
    "#a16207",
    "#be185d",
]
CHART_SERIES_DARK = [
    "#8299ff",
    "#77f2a1",
    "#fb923c",
    "#b1bfff",
    "#f08aa6",
    "#a3aac2",
    "#a78bfa",
    "#22d3ee",
    "#facc15",
    "#f472b6",
]
# Meaning-bearing chart colours (approved / rejected / pending / neutral info).
CHART_STATUS = {
    "success": "#428866",
    "danger": "#d22b2b",
    "warning": "#b45309",
    "info": "#4661dd",
}
CHART_STATUS_DARK = {
    "success": "#77f2a1",
    "danger": "#f87171",
    "warning": "#fbbf24",
    "info": "#8299ff",
}


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_colour: str) -> float:
    """WCAG 2.1 relative luminance of a ``#rrggbb`` colour."""
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(fg: str, bg: str) -> float:
    """WCAG 2.1 contrast ratio between two colours (1.0 to 21.0)."""
    a, b = relative_luminance(fg), relative_luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)
