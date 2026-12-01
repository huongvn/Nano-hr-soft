"""Build the Canopi wordmark (mark + "Canopi") as outlined SVG and the PNG sizes
listed in specs/001-ui-style/contracts/brand-assets.md.

Run from the repo root:
    uvx --with fonttools --with brotli python specs/001-ui-style/tools/build_wordmark.py
"""

import io
import re
import subprocess
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[3]
TOOLS = Path(__file__).resolve().parent
BUILD = TOOLS / "build"
FONT = (
    ROOT / "horilla_theme/static/cdn/googleapi/webfonts/UcCo3FwrK3iLTcviYwY.woff2"
)
LOGO = ROOT / "canopi-logo/logo.svg"

NAVY, BLUE, MINT, LIGHT_INK = "#01071d", "#5271ff", "#77f2a1", "#e7eaf4"
TEXT = "Canopi"
WEIGHT = 600


def text_path(font: TTFont, text: str, size: float, x0: float, baseline: float):
    """SVG path data for ``text`` set at ``size`` px, starting at (x0, baseline)."""
    glyph_set = font.getGlyphSet()
    cmap = font.getBestCmap()
    upm = font["head"].unitsPerEm
    scale = size / upm
    pen = SVGPathPen(glyph_set)
    x = x0
    for ch in text:
        name = cmap[ord(ch)]
        # y is flipped: font units grow upwards, SVG downwards.
        tpen = TransformPen(pen, (scale, 0, 0, -scale, x, baseline))
        glyph_set[name].draw(tpen)
        x += font["hmtx"][name][0] * scale
    return pen.getCommands(), x - x0


def mark_paths():
    """The three shapes of the mark (in the 640x640 viewBox), as (fill, element)."""
    svg = LOGO.read_text()
    shapes = re.findall(r"<(path|circle)\s+([^>]*?)/>", svg)
    out = []
    for tag, attrs in shapes:
        fill = re.search(r'fill="([^"]+)"', attrs).group(1).lower()
        out.append((fill, f"<{tag} {attrs}/>"))
    return out


def build_svg(dark: bool, font: TTFont) -> str:
    # Layout in a 1006 x 274 design box (the large wordmark's aspect ratio).
    height = 274.0
    mark_size = 214.0  # mark diameter
    pad_y = (height - mark_size) / 2
    gap = 48.0
    text_size = 176.0
    # Cap height ~ 0.727 em for Inter; centre the caps on the mark.
    cap = 0.727 * text_size
    baseline = pad_y + mark_size / 2 + cap / 2
    d, advance = text_path(font, TEXT, text_size, 0, baseline)
    width = mark_size + gap + advance
    ink = LIGHT_INK if dark else NAVY
    s = mark_size / 640.0
    parts = []
    for fill, el in mark_paths():
        new_fill = ink if fill == NAVY else fill
        parts.append(re.sub(r'fill="[^"]+"', f'fill="{new_fill}"', el))
    mark = f'<g transform="translate(0 {pad_y}) scale({s})">' + "".join(parts) + "</g>"
    word = f'<path fill="{ink}" transform="translate({mark_size + gap} 0)" d="{d}"/>'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" aria-label="Canopi">'
        f"{mark}{word}</svg>\n"
    )


def export_png(svg_path: Path, out: Path, width: int, height: int):
    """Fit the SVG inside width x height, centred on a transparent canvas."""
    tmp = BUILD / (out.stem + ".fit.svg")
    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg_path.read_text())
    vw, vh = float(vb.group(1)), float(vb.group(2))
    scale = min(width / vw, height / vh)
    ox, oy = (width - vw * scale) / 2, (height - vh * scale) / 2
    inner = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", svg_path.read_text().strip())
    tmp.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}"><g transform="translate({ox:.2f} {oy:.2f}) '
        f'scale({scale:.6f})">{inner}</g></svg>'
    )
    subprocess.run(
        [
            "inkscape",
            str(tmp),
            "--export-type=png",
            f"--export-filename={out}",
            f"--export-width={width}",
            f"--export-height={height}",
            "--export-background-opacity=0",
        ],
        check=True,
        capture_output=True,
    )


def main():
    BUILD.mkdir(exist_ok=True)
    font = TTFont(io.BytesIO(FONT.read_bytes()))
    font = instantiateVariableFont(font, {"wght": WEIGHT})
    light = BUILD / "canopi-wordmark.svg"
    dark = BUILD / "canopi-wordmark-dark.svg"
    light.write_text(build_svg(False, font))
    dark.write_text(build_svg(True, font))
    ui = ROOT / "static/images/ui"
    export_png(light, ui / "auth-logo.png", 200, 54)
    export_png(light, ui / "horilla-logo.png", 1006, 274)
    export_png(dark, ui / "canopi-wordmark-dark.png", 200, 54)
    print("wrote", light, dark, "and 3 PNGs in", ui)


if __name__ == "__main__":
    main()
