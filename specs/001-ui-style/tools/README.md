# Tools for 001-ui-style (not shipped)

One-off scripts that produce the Canopi brand assets and rewrites. Derived files are
regenerated with these scripts, never edited by hand (contracts/brand-assets.md).

| Script | Produces | Run (from repo root) |
|---|---|---|
| `build_wordmark.py` | `static/images/ui/auth-logo.png` (200×54), `static/images/ui/horilla-logo.png` (1006×274), `static/images/ui/canopi-wordmark-dark.png` (200×54), plus the intermediate `build/canopi-wordmark.svg` and `build/canopi-wordmark-dark.svg` | `uvx --with fonttools --with brotli python specs/001-ui-style/tools/build_wordmark.py` |
| `build_marks.py` | `static/images/ui/horilla-sticker-round.png` (900×900), `horilla_theme/static/horilla_theme/assets/img/horilla-logo.png` (500×528), `horilla_theme/static/horilla_theme/assets/img/logo.svg` | `python3 specs/001-ui-style/tools/build_marks.py` |
| `rebrand_po.py` | rewrites `horilla/locale/*/LC_MESSAGES/*.po` (Horilla → Canopi) | `python3 specs/001-ui-style/tools/rebrand_po.py` |

Requirements:

- **Inkscape** (`/usr/bin/inkscape`) for SVG → PNG export.
- **fontTools + brotli**, pulled in by `uvx`. They read the Inter variable webfont
  already bundled with the app
  (`horilla_theme/static/cdn/googleapi/webfonts/UcCo3FwrK3iLTcviYwY.woff2`, latin
  subset, SIL OFL 1.1).

The text "Canopi" is drawn from that font at weight 800 with tight tracking (-0.045em), and
the dot of the "i" is replaced by a mint disc that echoes the centre of the mark. It is emitted as SVG paths, so
no font file is installed or committed. The PNGs depend on no font at render time.

Source artwork: `canopi-logo/logo.svg` (mark: navy `#01071d`, blue `#5271ff`, mint
`#77f2a1`).
