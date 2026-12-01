"""Move dark-mode greys to the Canopi navy scale (spec 001-ui-style T040, data-model.md
"Dark-mode neutrals").

It is property-aware: the same grey can be a background in one declaration and a border
in another. It only touches:
  * horilla_theme/static/horilla_theme/assets/css/dark.css (already done by hand
    during T040; re-running is a no-op);
  * CSS rules whose selector mentions "dark", inside <style> blocks of templates;
  * JS ternaries ``isDark ? '<grey>' : ...`` (chart card, stroke and grid colours).
Semantic status tints (red/green/amber/blue backgrounds for badges) are left alone.

Usage (repo root):
    python3 specs/001-ui-style/tools/remap_dark_neutrals.py [--dry-run]
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

BG = {
    "#000000": "#01071d",
    "#000": "#01071d",
    "#111111": "#0a1128",
    "#121212": "#0a1128",
    "#1a1a1a": "#0a1128",
    "#1b1b1b": "#0a1128",
    "#1e1e1e": "#0a1128",
    "#1f1f1f": "#0a1128",
    "#202020": "#0f1631",
    "#222222": "#0f1631",
    "#242424": "#151d3b",
    "#252525": "#151d3b",
    "#2a2a2a": "#0f1631",
    "#2d2d2d": "#151d3b",
    "#2e2e2e": "#151d3b",
    "#303030": "#151d3b",
    "#333333": "#151d3b",
    "#333": "#151d3b",
    "#3a3a3a": "#1b2447",
    "#3d3d3d": "#1b2447",
    "#404040": "#222b52",
    "#444444": "#222b52",
    "#444": "#222b52",
}
BORDER = {
    "#2a2a2a": "#262d4a",
    "#333333": "#262d4a",
    "#333": "#262d4a",
    "#3a3a3a": "#2e3658",
    "#404040": "#2e3658",
    "#444444": "#2e3658",
    "#444": "#2e3658",
    "#555555": "#68708f",
    "#555": "#68708f",
    "#656565": "#68708f",
    "#666666": "#68708f",
    "#666": "#68708f",
}
TEXT = {
    "#dfdfdf": "#e7eaf4",
    "#dddddd": "#e7eaf4",
    "#ddd": "#e7eaf4",
    "#e0e0e0": "#e7eaf4",
    "#bbbbbb": "#a3aac2",
    "#bbb": "#a3aac2",
    "#aaaaaa": "#a3aac2",
    "#aaa": "#a3aac2",
    "#999999": "#a3aac2",
    "#999": "#a3aac2",
}
TOKEN = re.compile(r"#[0-9a-fA-F]{3,6}\b")


def swap(value, table, counter):
    def repl(m):
        low = m.group(0).lower()
        if low in table:
            counter[0] += 1
            return table[low]
        return m.group(0)

    return TOKEN.sub(repl, value)


def remap_declarations(css, counter):
    def decl(m):
        prop, val = m.group(1), m.group(2)
        p = prop.lower()
        if p.startswith("--"):  # custom property: classify by its name
            if any(k in p for k in ("bg", "surface", "panel", "card")):
                return f"{prop}:{swap(val, BG, counter)}"
            if any(k in p for k in ("border", "line", "rule")):
                return f"{prop}:{swap(val, BORDER, counter)}"
            if any(k in p for k in ("text", "ink", "mute", "fg")):
                return f"{prop}:{swap(val, TEXT, counter)}"
            return m.group(0)
        if p.startswith("background"):
            return f"{prop}:{swap(val, BG, counter)}"
        if p.startswith(("border", "outline")):
            return f"{prop}:{swap(val, BORDER, counter)}"
        if p in ("color", "fill", "stroke"):
            return f"{prop}:{swap(val, TEXT, counter)}"
        return m.group(0)

    return re.sub(r"(?<![\w-])([a-zA-Z-]+)\s*:([^;{}]*)", decl, css)


DARK_RULE = re.compile(r"([^{}]*\bdark\b[^{}]*)\{([^{}]*)\}", re.I)
STYLE = re.compile(r"(<style[^>]*>)(.*?)(</style>)", re.S | re.I)
# isDark ? '#242424' : ...   (card/stroke) and isDark ? "#444444" : ... (grid lines)
TERNARY = re.compile(r"""(isDark\s*\?\s*)(['"])(#[0-9a-fA-F]{3,6})\2""")


def remap_template(text, counter):
    def style_block(m):
        css = DARK_RULE.sub(
            lambda r: r.group(1) + "{" + remap_declarations(r.group(2), counter) + "}",
            m.group(2),
        )
        return m.group(1) + css + m.group(3)

    text = STYLE.sub(style_block, text)

    def ternary(m):
        low = m.group(3).lower()
        new = BG.get(low)
        if new:
            counter[0] += 1
            return f"{m.group(1)}{m.group(2)}{new}{m.group(2)}"
        return m.group(0)

    return TERNARY.sub(ternary, text)


def main(argv):
    dry = "--dry-run" in argv
    files = subprocess.run(
        ["git", "ls-files", "*.html"], cwd=ROOT, capture_output=True, text=True
    ).stdout.split()
    total = 0
    for name in files:
        if name.startswith(("specs/", "canopi-logo/")):
            continue
        path = ROOT / name
        text = path.read_text(encoding="utf-8")
        counter = [0]
        new = remap_template(text, counter)
        if counter[0]:
            total += counter[0]
            print(f"{counter[0]:4d}  {name}")
            if not dry:
                path.write_text(new, encoding="utf-8")
    # Shared stylesheets: only their dark-mode rules.
    css_files = sorted(
        (ROOT / "horilla_theme/static/horilla_theme/assets/css").glob("*.css")
    )
    css_files += [ROOT / "report/static/report/css/pivot_explorer.css"]
    for path in css_files:
        if path.name in ("dark.css", "tailwind.css"):
            continue
        text = path.read_text(encoding="utf-8")
        counter = [0]
        new = DARK_RULE.sub(
            lambda r, counter=counter: r.group(1)
            + "{"
            + remap_declarations(r.group(2), counter)
            + "}",
            text,
        )
        if counter[0]:
            total += counter[0]
            print(f"{counter[0]:4d}  {path.relative_to(ROOT)}")
            if not dry:
                path.write_text(new, encoding="utf-8")
    dark_css = ROOT / "horilla_theme/static/horilla_theme/assets/css/dark.css"
    counter = [0]
    new = remap_declarations(dark_css.read_text(encoding="utf-8"), counter)
    if counter[0]:
        total += counter[0]
        print(f"{counter[0]:4d}  {dark_css.relative_to(ROOT)}")
        if not dry:
            dark_css.write_text(new, encoding="utf-8")
    print(f"{total} dark greys {'would be ' if dry else ''}moved to the navy scale")


if __name__ == "__main__":
    main(sys.argv[1:])
