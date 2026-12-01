# Canopi brand reference

Use this page to answer "which colour or logo for X". It is maintained alongside the
code:

| What | Machine-readable source |
|---|---|
| Name, scales, role pairs, chart colours, legacy coral map | `horilla_theme/brand.py` |
| Default theme row (`HorillaColorTheme` "Canopi") | `brand.CANOPI_THEME` → `THEMES_DATA`, migration `horilla_theme/0003` |
| Chart colours in the browser | `window.CANOPI_CHART` in `horilla_theme/templates/index.html` |
| Dark mode surfaces | `horilla_theme/static/horilla_theme/assets/css/dark.css` |
| Logo artwork (canonical) | `canopi-logo/`; derived files come from `specs/001-ui-style/tools/` |

If you change a value here, change `brand.py` too. `horilla_theme/tests/test_brand_doc.py`
fails when they disagree. `test_canopi_palette` fails when a role pair drops below
WCAG AA.

## Name

- The product name is **Canopi**, the same in every language; it is never translated.
- Never show "Horilla" to users. Internal names (module paths, `X-Horilla-*` headers,
  `"product": "horilla"` in `/health/`, the stored `Horilla Bot` username) stay as
  they are.
- The system bot is shown as **Canopi Bot**.

## Logo

| Asset | Use |
|---|---|
| Mark (`canopi-logo/logo.svg`): navy ring, blue quarter, mint centre | Icons, favicons, avatar fallback |
| Wordmark, light (`static/images/ui/auth-logo.png` 200×54, `horilla-logo.png` 1006×274) | Light surfaces, e-mail headers |
| Wordmark, dark (`canopi-wordmark-dark.png`, `canopi-wordmark-dark-lg.png`) | Dark surfaces. The navy parts are drawn `#e7eaf4` |
| Mark, dark (`horilla_theme/assets/img/canopi-mark-dark.png`) | Sidebar fallback icon in dark mode |

- **Wordmark design:** a logotype, not typed text. It is set in Inter 800 with tight
  tracking, and the "i" dot is a mint disc that echoes the mark.
- **Dark surfaces:** the supplied navy ring reaches only 1.12:1 there, so always use
  the dark variant. Templates show both images, classed `oh-logo-light` and
  `oh-logo-dark`; `dark.css` hides the wrong one.
- **Header brand step:** the wordmark is 40px tall, the height of the page title.
  When white-labelling is on, the company name replaces it.

## Scales

| Step | Primary (blue) | Accent (mint) | Neutral (navy-tinted) |
|------|----------------|---------------|-----------------------|
| 50   | `#f5f6ff` | `#f7fef9` | `#f7f8fa` |
| 100  | `#eaeeff` | `#effdf4` | `#f1f2f6` |
| 200  | `#d4dcff` | `#ddfce8` | `#e4e6ec` |
| 300  | `#b1bfff` | `#c2f9d5` | `#cfd2de` |
| 400  | `#8299ff` | `#9df6bb` | `#8a91ab` |
| 500  | `#5271ff` (logo) | `#77f2a1` (logo) | `#5b6483` |
| 600  | `#4661dd` | `#65cf8d` | `#4b526c` |
| 700  | `#3a51bb` | `#54ab79` | `#383e51` |
| 800  | `#2e4199` | `#428866` | `#262936` |
| 900  | `#202f73` | `#2e604f` | `#1a2036` |
| 950  | `#131e4f` | `#1b3b3a` | `#01071d` (logo) |

**How the scales are built:** tints are the logo colour mixed with white; shades are
the logo colour mixed with the logo navy.

**In templates:** use the theme classes (`bg-primary-600`, `text-primary-600`,
`border-primary-300`…) or the injected `theme.primary_*` values. Do not use raw hex.

## Roles — light theme

| Need | Use | Ratio |
|------|-----|-------|
| Page background | neutral-50 `#f7f8fa` | — |
| Card / surface | `#ffffff` | — |
| Body text | neutral-900 `#1a2036` | 15.16 on page |
| Muted text | neutral-500 `#5b6483` | 5.84 on white |
| Input / control border | neutral-400 `#8a91ab` | 3.13 on white |
| Divider (decorative) | neutral-200 `#e4e6ec` | — |
| **Primary action** (button, link) | primary-600 `#4661dd`, hover primary-700 | white label 5.23 |
| Focus ring, active nav, brand accent | primary-500 `#5271ff` | 4.07 (non-text) |
| Positive badge / highlight | accent-500 `#77f2a1` + navy text | 14.29 |
| Success text | accent-900 `#2e604f` | 7.24 |
| Warning badge / text | `#fbbf24` + navy text / `#a14a06` | 11.99 / 6.00 |
| **Danger action** | `#d22b2b` + white label; text on tint `#b42323` / `#fdeeee` | 5.10 / 5.82 |
| Info | primary-600 | 5.23 |

**Never:** mint (any step ≤ 700) or blue-500 as text on white. Colour alone for status;
always add a label or icon.

## Roles — dark theme

| Need | Use | Ratio |
|------|-----|-------|
| Page background | `#01071d` (logo navy) | — |
| Sunken panel | `#0a1128` | — |
| Surface | `#0f1631` | — |
| Card | `#151d3b` | — |
| Raised / hover | `#1b2447` / `#222b52` | — |
| Body text | `#e7eaf4` | 14.82 on surface, 13.75 on card |
| Muted text | `#a3aac2` | 7.70 / 7.15 |
| Control border | `#68708f` | 3.65 on surface |
| Decorative border | `#262d4a` / `#2e3658` | — |
| **Primary action** | primary-400 `#8299ff` + navy label | 7.58 |
| Accent text | primary-300 `#b1bfff` | 9.26 on card |
| Success / warning / danger | `#77f2a1` / `#fbbf24` / `#f87171` | 12.72 / 10.67 / 6.44 |

## Charts

Read the colours from `window.CANOPI_CHART`. It picks light or dark by itself.

```js
const COLORS = CANOPI_CHART.series;                    // categorical, 10 colours
colors: [CANOPI_CHART.status.success, CANOPI_CHART.status.danger]  // meaning-bearing
```

| # | Light (on white) | Dark (on `#151d3b`) |
|---|---|---|
| 1 | `#5271ff` | `#8299ff` |
| 2 | `#428866` | `#77f2a1` |
| 3 | `#c2410c` | `#fb923c` |
| 4 | `#2e4199` | `#b1bfff` |
| 5 | `#e0567a` | `#f08aa6` |
| 6 | `#5b6483` | `#a3aac2` |
| 7 | `#7c3aed` | `#a78bfa` |
| 8 | `#0e7490` | `#22d3ee` |
| 9 | `#a16207` | `#facc15` |
| 10 | `#be185d` | `#f472b6` |

Status colours (success / danger / warning / info):

- Light: `#428866` / `#d22b2b` / `#b45309` / `#4661dd`.
- Dark: `#77f2a1` / `#f87171` / `#fbbf24` / `#8299ff`.

Every chart colour is at least 3:1 against its background (WCAG 1.4.11). Excel/PDF
exports are always on white and use the light series (`report/chart_render.py`,
`report/export.py`).

## Adding a colour

1. Add it to `horilla_theme/brand.py`, under a role, not as a loose hex.
2. If it carries text or a control, add its pair to `LIGHT_ROLES` / `DARK_ROLES`.
   `test_canopi_palette` enforces the threshold.
3. Add a row to this page. `test_brand_doc` checks the scales against `brand.PALETTE`.
