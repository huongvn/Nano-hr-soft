# Research: Canopi Rebrand and Colour Palette

Inventory taken on branch `001-ui-style` (commit `4c73c27b6`).

Counts exclude `tests/`, `migrations/`, vendored `static/build/vendor/` and code comments
unless stated otherwise.

## R1. Where users see "Horilla"

| Surface | Where it comes from | Count |
|---|---|---|
| Browser tab title | `white_label_company_name` context processor (`base/context_processors.py:221`); the fallback is the literal `"Horilla"` | 1 source, used by `index.html` and others |
| Login, error and first-run pages | `{% trans "Horilla" %}`, `{% trans "Horilla HRMS" %}`, logo `alt` text in `templates/` and `horilla_theme/templates/` | ~30 template lines |
| Sidebar version tooltip, system preferences, setup checklist | `{% trans "Horilla HR version" %}`, `"Horilla HR"`, `"Get started with Horilla HR"` | 4 |
| Careers / public pages | `hq_company.company\|default:"Horilla"` | 4 templates (recruitment, disabled here but shipped) |
| Integration help text | `"…integrate WhatsApp / LinkedIn / Google meet to Horilla."` | 4 |
| Report emails and exports | `report/delivery.py`, `report/async_export.py`, `report/export.py`, `report/views/standard_reports.py`: subjects, product name, workbook creator/title | ~12 strings |
| Activity feed / history actor | `_("Horilla Bot")` in `horilla_audit`, `horilla_views/history_methods.py` | 6 |
| Dashboard / import copy | `base/dashboard.py:225`, `base/sidebar.py:782`, `master_import` hints | 4 |
| Guided tour (JS) | `static/build/js/dashboardDriver.js`: `gettext('Horilla dashboard section')`, `'Horilla Hr Apps…'` | 2 |
| API docs | `horilla_api/urls.py`: `title="Horilla API"`, terms URL, `support@horilla.com` | 3 |
| Legacy static auth pages | `static/auth/*.html` titles | 3 |
| Translations | `horilla/locale/<13 langs>/LC_MESSAGES/django.po` (+ `djangojs.po`), lines mentioning Horilla | ~650 lines |
| Logo images with the word "Horilla" drawn in | `static/images/ui/auth-logo.png` (200×54 wordmark), `static/images/ui/horilla-logo.png` (1006×274), `horilla_theme/.../img/horilla-logo.png`, `horilla_theme/.../img/logo.svg`, `static/images/ui/horilla-sticker-round.png` (used in emails/PDFs by `leave/threading.py`, `base/forms.py`, `onboarding/views.py`) | 5 files |
| Favicons | `static/favicons/` (16, 32, .ico, android 192/512). 31 templates link `favicons/apple-touch-icon.png` | 6 files |
| Documentation links | `{{ DOC_BASE_URL }}/blogs/...horilla-hrms/` info icons and "learn more" links, `https://www.horilla.com` | 28 files |

**Decision**: change every row above. Keep internal names (module names, URL paths,
`HorillaModel`, the `X-Horilla-*` response headers, code comments, the bot user's stored
username) as the spec's FR-017 allows.

**Rationale**: the spec limits the rebrand to what users see or receive (Q1 = A).

**Alternatives considered**: renaming modules and files was rejected in clarification
Q1.

## R2. Keep `"product": "horilla"` in `/health/`

`horilla/urls.py:56` returns `{"status": "ok", "product": "horilla", "api": …}`. Mobile and
API clients read this machine identifier to recognise a compatible server
(`horilla/urls.py:42-50`).

**Decision**: leave it unchanged.

**Rationale**: it is a protocol identifier, not text a person reads (FR-017). Changing
it breaks existing mobile clients.

**Alternatives considered**: changing it to `canopi`. Rejected: this is a breaking API
change with no user benefit.

## R3. Bot actor name

The system user is looked up by the stored username `"Horilla Bot"` in 7 scheduler and
command call sites (`base/scheduler.py`, `asset/scheduler.py`,
`base/management/commands/createhorillauser.py`). Feeds render the fallback label
`_("Horilla Bot")`.

**Decision**:
- Change the displayed labels to `_("Canopi Bot")`, and the ui-avatars URL name to
  `Canopi+Bot`.
- Keep the stored username and the lookups as they are.
- Wherever the actor *is* that bot user, render the label "Canopi Bot" rather than its
  username.

**Rationale**: renaming the row would need a data migration plus seven lookup changes,
for no visible difference once the display is handled.

**Alternatives considered**: a data migration renaming the user. Rejected under FR-017
(stored data keeps its names).

## R4. Wordmark assets

Canopi supplies only the mark (`canopi-logo/logo.svg`, 3 shapes) and favicon/touch
sizes. The current UI shows wordmark images (logo with the name drawn next to it) on
auth pages, in email headers and in the sidebar fallback.

**Decision**: build `canopi-wordmark.svg` as the mark plus the text "Canopi", set in
Inter SemiBold with the text converted to outlines. Then export PNGs at the existing
sizes with Inkscape (installed on the dev host), plus a dark-surface variant:

- `canopi-wordmark.png` at 200×54 and 1006×274, so existing layouts keep their size;
- `canopi-wordmark-dark.png`, whose navy ring and text are drawn in `#e7eaf4`.

Replace the content of the existing files in place, so the ~40 template references keep
working; only `alt` text changes.

**Rationale**:
- The app already uses Inter for body text (`cdn/googleapi/css/inter-font-style.css`),
  so the wordmark matches the UI.
- Outlined text renders the same in every email client and PDF renderer, with no font
  dependency.
- Inter is OFL-licensed, so redistribution is fine.

**Alternatives considered**:
- Mark-only everywhere. Rejected: the auth pages and emails need the product name
  visible when images are blocked (spec edge case) and when the mark is unfamiliar.
- New file names with every template edited. Rejected: about 40 extra template edits
  for no user-visible gain, and internal file names may keep their names (FR-017).

**Follow-up**: if the owner later supplies an official wordmark, it drops into the same
file paths.

## R5. How colour reaches the screen

There are five layers, all of which must change.

1. **`HorillaColorTheme` rows** (`horilla_theme/models.py`). There are 13 seeded themes
   (`THEMES_DATA`). The default is "Coral Red Theme (Default)" with `primary_600 =
   #E54F38`. A company can pick its own theme (`CompanyTheme`, 0 rows here).
   `index.html` injects the active theme's values over the compiled CSS.
2. **Template fallbacks**: `{{ theme.primary_600|default:"#E54F38" }}` and similar,
   ~42 in `index.html` and ~38 in `header_scripts.html`. These are used when no theme
   resolves.
3. **Compiled CSS**: `tailwind.css`, `global.css` (34 hits), `v1_styles.css` (50), plus
   hard-coded hex in ~20 templates (login, reset, report catalog, profile view…).
4. **Tailwind runtime config**: `assets/js/tailwind.config.js` (`primary`, `secondary`,
   `brand`, `dark`), loaded by `tailwindcdn.js` for utilities `tailwind.css` lacks.
5. **Dark mode**: `body.dark` in `dark.css` (636 lines). It uses pure black (`#000`) and
   greys (`#333`, `#bbb`) plus `var(--primary-300)` for accent text.

**Decisions**:

- **Theme data**: add a "Canopi" entry first in `THEMES_DATA` with `is_default=True`, and
  drop the default flag from Coral Red. A data migration
  (`horilla_theme/migrations/0003_canopi_default_theme.py`) creates the Canopi row on
  existing databases and makes it the default theme.
  - The migration does not touch `CompanyTheme`, so companies that chose a theme keep it
    (constitution IV).
  - Reverse: give the default flag back to "Coral Red Theme (Default)" and delete the
    Canopi row only if no `CompanyTheme` uses it.
  - Coral Red stays in the theme list as an optional theme. Its name drops "(Default)".
    That rename is done by the same migration, matched by the old name.
- **Template fallbacks**: replace every `|default:"<horilla hex>"` with the Canopi value
  of the same role. Use the mapping table in data-model.md.
- **Compiled/static CSS and template hex**: run a scripted, reviewed find-and-replace
  using the same old→new hex mapping, scoped to `horilla_theme/static/.../css/*.css`,
  `tailwind.config.js` and the templates found in R5.3. Each replacement is reviewed in
  the diff; no blanket regex over the repo.
- **Dark mode**: in `dark.css`, swap the neutral literals for the navy-based dark
  palette:
  - `#000000` → `#01071d`
  - `#333333` panels → `#0f1631`
  - `#bbbbbb` text → `#a3aac2`
  - borders → `#262d4a`, or `#68708f` on controls

  Keep `var(--primary-300)` for accent text; with the Canopi theme that resolves to
  `#b1bfff`, which reads well on navy.

**Rationale**:
- Using the existing theme system means the palette also flows through every
  `theme.*` injection, the theme picker and the per-company override.
- The mapping-driven replacement keeps the change mechanical and reviewable.

**Alternatives considered**:
- Rewriting the theme layer around CSS custom properties. Rejected: a large refactor
  beyond the spec's "colours change, layouts don't".
- Editing only the DB theme. Rejected: compiled CSS and fallbacks would still show coral
  wherever the theme is not injected (login before company resolution, emails, PDFs).

## R6. Palette values and theme-field mapping

**Decision**: use the palette in `palette.md`, which passes 21 of 21 contrast checks.

The theme has 10 primary steps (50–900), 7 `dark_*` steps and 10 `secondary_*` steps,
so map as follows:

- `primary_*` ← blue scale;
- `dark_*` ← navy neutrals, keeping each step's role (text, muted text, borders);
- `secondary_*` ← neutral scale. Steps 400–600 mirror primary 300/400/600, because
  Coral uses them as primary copies.

The full table is in data-model.md.

Primary-600 (`#4661dd`) is the step used for buttons and links (white text 5.23:1). The
logo blue `#5271ff` sits at 500 and is used for focus, active states and brand accents
only.

## R7. Removing documentation links (Q2 = A)

28 files use `{{ DOC_BASE_URL }}` or a direct `horilla.com` link. Most are the `oh-info`
icon with a `data-doc-url` attribute that opens the doc link, or a "Learn more" anchor.

**Decision**:
- Drop the `data-doc-url` attribute and "Learn more" anchors. The info icon keeps its
  tooltip text, so no empty icon is left (FR-016).
- Remove `terms_of_service` and `contact` from the Swagger `openapi.Info`.
- Leave the `DOC_BASE_URL` setting and context processor in place but unused by the
  shipped templates, so no settings change is forced on operators.

**Rationale**: the tooltips carry the help text; the external link was an extra.

**Alternatives considered**: blanking `DOC_BASE_URL`. Rejected: that leaves dead
`href="/blogs/…"` links (FR-016 forbids empty controls).

## R8. Translations

`.mo` files are not committed; they are compiled at image build (`compilemessages`).

**Decision**:
- After the source strings change, run `makemessages -a` with the Makefile's
  `I18N_EXCLUDES`.
- Then update every `msgid` and `msgstr` that names Horilla to Canopi in all 13
  locales:
  - Translated texts keep their translation, with only the product name swapped.
  - Strings whose translation would otherwise fall back to the old msgid are fixed in
    the same pass.
- Run `compilemessages` to confirm the catalogues compile.

**Rationale**: FR-005 and the "missing translations" edge case. The product name is not
translated (Assumption 1), so a literal swap is correct.

**Alternatives considered**: leaving the translations to fall back to English. Rejected:
existing translated msgstrs still say Horilla.

## R9. Verification approach

- **Brand guard test** (new, `horilla_theme/tests/test_brand_guard.py`):
  1. Scan the shipped templates and the Python/JS sources' translatable strings for
     `\bHorilla\b` outside comments and identifiers. Allow-list the internal names from
     R2/R3.
  2. Render the login, password-reset, error and dashboard pages with the test client,
     plus a report email body, and assert that "Horilla" is absent from visible text and
     `<title>`.
- **Palette test** (new, `horilla_theme/tests/test_canopi_palette.py`):
  - Compute WCAG contrast for every role pair in data-model.md and assert the
    thresholds (4.5 / 3.0).
  - Assert the Canopi theme exists and is the default after migrations.
  - Assert no `HorillaColorTheme` default is coral.
- **Migration test**: apply `0003` forward and backward on a database seeded with the
  13 themes and one `CompanyTheme` row.
- **Manual/visual**: the ui-ux-pro-max pre-delivery checklist on the representative
  screen set, in light and dark.
- **Crawl**: the rolled-back admin crawl used earlier on this repo, extended to grep
  rendered HTML for "Horilla", run with all modules installed. SC-001 is measured on
  the visible text it collects.
