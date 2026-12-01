"""
The Canopi brand: product name and colour palette, in one importable place.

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
}

# Dashboard chart series order (palette.md "Charts").
CHART_SERIES = ["#5271ff", "#54ab79", "#f59e0b", "#2e4199", "#e0567a", "#5b6483"]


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
