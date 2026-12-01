"""Export the Canopi mark to the mark-only asset paths in
specs/001-ui-style/contracts/brand-assets.md.

Run from the repo root:
    python3 specs/001-ui-style/tools/build_marks.py
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD = Path(__file__).resolve().parent / "build"
LOGO = ROOT / "canopi-logo/logo.svg"


def shapes(dark: bool = False) -> str:
    """The mark's shapes; on dark surfaces the navy ring is drawn light (FR-015)."""
    svg = LOGO.read_text()
    out = "".join(
        f"<{t} {a}/>" for t, a in re.findall(r"<(path|circle)\s+([^>]*?)/>", svg)
    )
    return out.replace('fill="#01071d"', 'fill="#e7eaf4"') if dark else out


def fitted_svg(
    width: float, height: float, pad: float, background: str = "", dark: bool = False
) -> str:
    """The 640x640 mark centred in width x height with ``pad`` (fraction) margin."""
    box = min(width, height) * (1 - 2 * pad)
    s = box / 640.0
    ox, oy = (width - box) / 2, (height - box) / 2
    bg = (
        f'<rect width="{width}" height="{height}" fill="{background}"/>'
        if background
        else ""
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}" role="img" aria-label="Canopi">{bg}'
        f'<g transform="translate({ox:.3f} {oy:.3f}) scale({s:.6f})">{shapes(dark)}</g></svg>\n'
    )


def png(svg_text: str, out: Path, width: int, height: int):
    tmp = BUILD / (out.stem + ".mark.svg")
    tmp.write_text(svg_text)
    subprocess.run(
        [
            "inkscape",
            str(tmp),
            "--export-type=png",
            f"--export-filename={out}",
            f"--export-width={width}",
            f"--export-height={height}",
        ],
        check=True,
        capture_output=True,
    )


def main():
    BUILD.mkdir(exist_ok=True)
    # Email / PDF inline logo: mark on white, round-safe padding.
    png(
        fitted_svg(900, 900, 0.12, "#ffffff"),
        ROOT / "static/images/ui/horilla-sticker-round.png",
        900,
        900,
    )
    # Theme fallback raster: transparent, centred.
    png(
        fitted_svg(500, 528, 0.04),
        ROOT / "horilla_theme/static/horilla_theme/assets/img/horilla-logo.png",
        500,
        528,
    )
    # Dark-surface variant of the theme fallback (sidebar in dark mode).
    png(
        fitted_svg(500, 528, 0.04, dark=True),
        ROOT / "horilla_theme/static/horilla_theme/assets/img/canopi-mark-dark.png",
        500,
        528,
    )
    # Theme fallback vector, same 75x58 box as the file it replaces.
    (ROOT / "horilla_theme/static/horilla_theme/assets/img/logo.svg").write_text(
        fitted_svg(75, 58, 0.0)
    )
    print("wrote 4 mark assets")


if __name__ == "__main__":
    main()
