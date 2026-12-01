# Data Model: Canopi Rebrand and Colour Palette

No new tables or fields. The feature adds one row to an existing table and changes
which row is the default. Everything else is static assets and strings.

## Entity: HorillaColorTheme (existing, `horilla_theme/models.py`)

New row **"Canopi"**:

- `description = "Canopi brand palette (navy, blue, mint)"`
- `is_default = True`

Only one default exists; `save()` already enforces this.

| Field | Value | Role / source |
|---|---|---|
| primary_50 | `#f5f6ff` | blue tint |
| primary_100 | `#eaeeff` | active nav background |
| primary_200 | `#d4dcff` | hover background, accordion header |
| primary_300 | `#b1bfff` | soft border; dark-mode accent text |
| primary_400 | `#8299ff` | dark-mode primary button / link |
| primary_500 | `#5271ff` | **logo blue**: focus ring, active indicator, brand accents (not for text on white) |
| primary_600 | `#4661dd` | primary button fill, links (white text 5.23:1) |
| primary_700 | `#3a51bb` | primary hover |
| primary_800 | `#2e4199` | primary pressed |
| primary_900 | `#202f73` | deep accent |
| dark_50 | `#e4e6ec` | divider |
| dark_100 | `#8a91ab` | control border (3.13:1 on white) |
| dark_200 | `#5b6483` | muted text (5.84:1 on white) |
| dark_300 | `#383e51` | strong secondary text |
| dark_400 | `#4b526c` | icon / meta text |
| dark_500 | `#1a2036` | body text |
| dark_600 | `#01071d` | **logo navy**: headings, darkest ink |
| secondary_50 | `#f7f8fa` | page background |
| secondary_100 | `#f1f2f6` | subtle panel |
| secondary_200 | `#e4e6ec` | border |
| secondary_300 | `#cfd2de` | strong border |
| secondary_400 | `#b1bfff` | mirrors primary_300 (Coral pattern) |
| secondary_500 | `#8299ff` | mirrors primary_400 |
| secondary_600 | `#4661dd` | mirrors primary_600 |
| secondary_700 | `#383e51` | |
| secondary_800 | `#262936` | |
| secondary_900 | `#1a2036` | |

Existing row **"Coral Red Theme (Default)"** is renamed to **"Coral Red Theme"** and gets
`is_default = False`. All other rows are unchanged.

**CompanyTheme** (existing) is untouched. A company that selected a theme keeps it.
Companies without a selection resolve to the default theme, which is now Canopi.

**State transitions** (migration `0003`):

- Forward: if no row named "Canopi" exists, create it. Set it as default, clear the
  others' default flag, and rename Coral.
- Backward: restore Coral as the default and its old name. Delete the "Canopi" row
  unless some `CompanyTheme` references it; in that case keep it as non-default.

## Static colour mapping (old Horilla → Canopi)

Used for template fallbacks, compiled CSS, `tailwind.config.js` and template literals.
Matching is case-insensitive.

| Old (Coral) | Role | New (Canopi) |
|---|---|---|
| `#E54F38` | primary_600 / brand_600 | `#4661dd` |
| `#ce4732` | primary_700 / brand_700 | `#3a51bb` |
| `#AC3B2A` | primary_800 / brand_800 | `#2e4199` |
| `#672419` | primary_900 | `#202f73` |
| `#F7C8C1` | primary_500 tint (used as soft fill) | `#b1bfff` (primary_300) |
| `#FBE5E1` | primary_400 tint | `#d4dcff` (primary_200) |
| `#FCEDEB` | primary_300 tint | `#eaeeff` (primary_100) |
| `#FEF6F5` | primary_200 tint | `#f5f6ff` (primary_50) |
| `#FFF5F1` | primary_100 tint | `#f5f6ff` (primary_50) |
| `#501C14` | dark_300 (reddish brown) | `#383e51` |
| `#190906` | dark_500 (near-black brown) | `#1a2036` |
| `hsl(8, …)` coral variants | brand hue in a few gradients | the same role from the table above (reviewed by hand) |

Coral's tints are named one step "darker" than their lightness suggests. The mapping
follows how each hex is used (soft fill, hover background), not its old step number.

## Dark-mode neutrals (`dark.css`)

| Old | New | Role |
|---|---|---|
| `#000000` (body.dark background) | `#01071d` | page background (logo navy) |
| `#333333` / `#1f1f1f`-style panels | `#0f1631` | surface / card |
| `#bbbbbb` | `#a3aac2` | muted text (7.70:1) |
| white text | `#e7eaf4` | body text (14.82:1) |
| panel borders | `#262d4a` (decorative) / `#68708f` (controls, 3.65:1) | border |

## Brand asset set (files)

The paths are kept, so templates do not change. See `contracts/brand-assets.md`.

## Validation rules (from the spec)

- Every text/background role pair: ≥ 4.5:1; large text and UI boundaries: ≥ 3.0:1
  (FR-012).
- Mint (any step ≤ 700) and `primary_500` are never used as text on white.
- Exactly one default theme after migration.
