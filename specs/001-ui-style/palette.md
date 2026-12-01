# Canopi Palette — proposal (input to /speckit-plan)

Derived from the logo mark: navy `#01071d`, blue `#5271ff`, mint `#77f2a1`.

- **Tints** are the logo colour mixed with white.
- **Shades** are the logo colour mixed with the logo navy, so every step stays in the
  brand family.

Contrast ratios were checked with the WCAG 2.1 formula.

The method follows `ui-ux-pro-max`:

- semantic roles rather than raw hex;
- 4.5:1 for text and 3:1 for UI boundaries;
- dark mode uses lighter tonal variants, not inversion;
- colour is never the only signal.

## Scales

| Step | Primary (blue) | Accent (mint) | Neutral (navy-tinted) |
|------|----------------|---------------|-----------------------|
| 50   | `#f5f6ff` | `#f7fef9` | `#f7f8fa` |
| 100  | `#eaeeff` | `#effdf4` | `#f1f2f6` |
| 200  | `#d4dcff` | `#ddfce8` | `#e4e6ec` |
| 300  | `#b1bfff` | `#c2f9d5` | `#cfd2de` |
| 400  | `#8299ff` | `#9df6bb` | `#8a91ab` |
| 500  | **`#5271ff`** (logo) | **`#77f2a1`** (logo) | `#5b6483` |
| 600  | `#4661dd` | `#65cf8d` | `#4b526c` |
| 700  | `#3a51bb` | `#54ab79` | `#383e51` |
| 800  | `#2e4199` | `#428866` | `#262936` |
| 900  | `#202f73` | `#2e604f` | `#1a2036` |
| 950  | `#131e4f` | `#1b3b3a` | **`#01071d`** (logo) |

## Roles — light theme

| Role | Value | Checked against | Ratio |
|------|-------|-----------------|-------|
| Page background | neutral-50 `#f7f8fa` | — | — |
| Card / surface | `#ffffff` | — | — |
| Body text | neutral-900 `#1a2036` | page bg | 15.16 |
| Muted text | neutral-500 `#5b6483` | white / page bg | 5.84 / 5.50 |
| Input / control border | neutral-400 `#8a91ab` | white | 3.13 |
| Divider (decorative only) | neutral-200 `#e4e6ec` | — | — |
| Primary button fill / link | primary-600 `#4661dd` (hover 700) | white text | 5.23 |
| Brand accent, focus ring, active nav | primary-500 `#5271ff` | white | 4.07 (≥3 for non-text) |
| Highlight / positive badge | accent-500 `#77f2a1` with navy text | navy | 14.29 |
| Success text | accent-900 `#2e604f` | white | 7.24 |
| Warning badge / text | `#fbbf24` with navy text / `#a14a06` | navy / white | 11.99 / 6.00 |
| Danger button / text on tint | `#d22b2b` (white text) / `#b42323` on `#fdeeee` | — | 5.10 / 5.82 |
| Info | primary-600 | white | 5.23 |

Never use mint (any step ≤ 700) or blue-500 as text on white.

## Roles — dark theme

| Role | Value | Checked against | Ratio |
|------|-------|-----------------|-------|
| Page background | navy `#01071d` | — | — |
| Card / surface | `#0f1631` | — | — |
| Body text | `#e7eaf4` | surface | 14.82 |
| Muted text | `#a3aac2` | surface | 7.70 |
| Control border | `#68708f` | surface | 3.65 |
| Primary button / link | primary-400 `#8299ff` (navy text on buttons) | navy / surface | 7.58 / 6.74 |
| Success | accent-500 `#77f2a1` | surface | 12.72 |
| Warning | `#fbbf24` | surface | 10.67 |
| Danger | `#f87171` | surface | 6.44 |

## Logo usage

- **Light surfaces**: use the logo as supplied.
- **Dark surfaces**: use a variant whose navy ring is drawn in `#e7eaf4`. The supplied
  navy reaches only 1.12:1 on the dark surface; the variant reaches 14.82:1. The blue
  and mint parts stay unchanged.

## Charts (series order)

| # | Light (on white) | Dark (on `#151d3b`) |
|---|---|---|
| 1 | `#5271ff` primary-500 | `#8299ff` |
| 2 | `#428866` accent-800 | `#77f2a1` |
| 3 | `#c2410c` burnt orange | `#fb923c` |
| 4 | `#2e4199` primary-800 | `#b1bfff` |
| 5 | `#e0567a` rose | `#f08aa6` |
| 6 | `#5b6483` neutral-500 | `#a3aac2` |
| 7 | `#7c3aed` violet | `#a78bfa` |
| 8 | `#0e7490` teal | `#22d3ee` |
| 9 | `#a16207` ochre | `#facc15` |
| 10 | `#be185d` magenta | `#f472b6` |

Status charts (approved / rejected / pending / info):

- Light: `#428866` / `#d22b2b` / `#b45309` / `#4661dd`.
- Dark: `#77f2a1` / `#f87171` / `#fbbf24` / `#8299ff`.

Every colour is at least 3:1 against its chart background (WCAG 1.4.11). The first
draft's `#54ab79` (2.81 on white) and `#f59e0b` (2.15) were replaced during US2.
Exports (Excel/PDF) are always on white, so they use the light series.

The colours alternate light/dark and warm/cool, so adjacent series stay distinguishable.
