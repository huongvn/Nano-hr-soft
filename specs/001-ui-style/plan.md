# Implementation Plan: Canopi Rebrand and Colour Palette

**Branch**: `001-ui-style` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-ui-style/spec.md`

## Summary

Replace every user-visible "Horilla" with "Canopi" and apply a logo-derived palette in
the light and dark themes. Internal names (modules, paths, stored data, machine API
fields) stay unchanged.

The rebrand covers:

- text in templates, Python and JS strings, emails, exports, the API docs title and
  13 translation catalogues;
- favicons, the web-app manifest and wordmark images. Wordmark images are replaced in
  place at the same paths;
- documentation links to horilla.com, which are removed.

Colour is delivered through the existing theme system:

- a new "Canopi" `HorillaColorTheme` becomes the default via a reversible data
  migration;
- the coral fallbacks hard-coded in templates, the compiled CSS, `tailwind.config.js`
  and `dark.css` are remapped through one reviewed old→new hex table;
- dark mode moves from black/grey to the navy scale.

The palette (`palette.md`, made with ui-ux-pro-max's method) passes 21 of 21 WCAG AA
checks.

## Technical Context

**Language/Version**: Python 3.12 (Docker image), Django 5.2

**Primary Dependencies**:
- Django templates with HTMX;
- Tailwind: a precompiled `tailwind.css`, plus runtime `tailwind.config.js` through
  `tailwindcdn.js`;
- drf-yasg (API docs) and openpyxl (exports);
- Inkscape on the dev host, for wordmark PNG export only.

**Storage**: PostgreSQL 16. One data migration adds and sets the default row in
`horilla_theme_horillacolortheme`; there are no schema changes.

**Testing**: Django `TestCase` / `SimpleTestCase` in the owning apps' `tests/` packages.
Tests run in the web container with `HORILLA_DISABLED_APPS=` (all modules installed).

**Target Platform**: web, in desktop and mobile browsers, light and dark modes. The app
runs in Linux containers.

**Project Type**: server-rendered web application (Django monolith)

**Performance Goals**: no regression. The assets have the same pixel sizes; favicon and
wordmark files are ≤ 30 KB each.

**Constraints**:
- WCAG 2.1 AA contrast (FR-012).
- No change to machine contracts (`contracts/external-surfaces.md`).
- No schema migration.
- The LGPL notices stay.

**Scale/Scope**:
- ~30 template lines, ~25 Python strings, 2 JS strings;
- ~650 `.po` lines in 13 locales, 28 doc-link files;
- 13 static asset files;
- ~200 hard-coded colour literals across ~25 CSS and template files, plus `dark.css`
  (636 lines).

## Constitution Check

*GATE: must pass before Phase 0 research; re-checked after Phase 1 design.*

Constitution v1.1.0.

| Principle | How this feature complies | Status |
|---|---|---|
| I. Optional Modules Stay Optional | Edits are string/asset/colour swaps inside existing templates and modules, with no new cross-module imports. Templates of optional apps (recruitment, payroll…) change only their text. The brand guard test runs with all modules installed; the crawl also runs with `HORILLA_DISABLED_APPS` set. | PASS |
| II. Tested Change | New `test_brand_guard`, `test_canopi_palette` and a forward/backward migration test, each failing before the change. Existing suites must stay green. | PASS |
| III. Scoped and Secure by Default | No permission, query-scoping or auth change. Removing external doc links reduces outbound links. Swagger visibility (public only in DEBUG) is unchanged. | PASS |
| IV. Data and Upgrade Safety | The data migration only adds a theme row and moves the default flag. `CompanyTheme` choices and all data are untouched, and the reverse is defined. No migration depends on an optional app. CHANGELOG gets an entry under **Changed**, noting that the default theme becomes Canopi. | PASS |
| V. Horilla Conventions and Quality Gates | Extends `THEMES_DATA` and the existing theme system rather than adding a new mechanism. Black 24.4.2, isort 5.13.2 and ruff 0.16.5 on touched files; `[UPDT] HORILLA_THEME: …` commit style; Unreleased CHANGELOG entry. | PASS |
| Workflow: branches | Work on `001-ui-style`, branched from `develops`; PR to `develops` only. No merge to `main` without the owner's word. | PASS |
| Workflow: Spec Kit | spec → clarify (2 questions answered) → plan → tasks → implement. | PASS |

**Known gap, outside this feature**: CI workflows still trigger only on `dev/v2.0` and
`2.0`, so the Quality and Unit-test gates will not run on a PR to `develops`. Until a
separate feature fixes the triggers, the gates in `quickstart.md` §1 are run locally and
their output is pasted into the PR.

**Post-design re-check (after Phase 1)**: all gates still PASS.

- data-model.md adds no schema.
- The contracts keep every machine surface unchanged.
- The migration in R5 is reversible.

## Project Structure

### Documentation (this feature)

```text
specs/001-ui-style/
├── spec.md
├── palette.md                # proposed palette + contrast table (ui-ux-pro-max method)
├── plan.md                   # this file
├── research.md               # R1–R9 decisions
├── data-model.md             # Canopi theme row, old→new colour map, dark neutrals
├── quickstart.md             # validation guide
├── contracts/
│   ├── brand-assets.md       # asset paths/sizes kept, content replaced
│   └── external-surfaces.md  # what changes vs. machine contracts that must not
├── checklists/requirements.md
└── tasks.md                  # next: /speckit-tasks
```

### Source code touched (repository root)

```text
canopi-logo/                                  # source artwork (owner-supplied)
static/favicons/                              # replaced + apple-touch-icon, favicon.svg, site.webmanifest
static/images/ui/                             # auth-logo.png, horilla-logo.png, horilla-sticker-round.png (contents), canopi-wordmark-dark.png
horilla_theme/
├── models.py                                 # THEMES_DATA: Canopi first & default
├── migrations/0003_canopi_default_theme.py   # data migration (new)
├── static/horilla_theme/assets/
│   ├── css/{tailwind,global,v1_styles,dark}.css   # colour remap; dark.css navy neutrals
│   ├── js/tailwind.config.js                 # palette
│   └── img/{logo.svg,horilla-logo.png}       # Canopi mark
├── templates/                                # index.html + header_scripts.html fallbacks, auth pages, alt text, doc links
└── tests/test_brand_guard.py, test_canopi_palette.py, test_canopi_theme_migration.py   # new
templates/                                    # login, 403/404/405, initialize_database/*, dashboard
base/                                         # context_processors.py fallback, dashboard/sidebar strings, templates (auth, setup checklist, settings)
report/                                       # delivery.py, async_export.py, export.py, views/standard_reports.py
horilla_audit/, horilla_views/history_methods.py   # "Canopi Bot" display label
horilla_api/urls.py                           # openapi.Info title; drop terms/contact
master_import/, whatsapp/, horilla_meet/, recruitment/ templates & strings   # text only
static/build/js/dashboardDriver.js            # tour strings
static/auth/*.html                            # legacy titles
horilla/locale/*/LC_MESSAGES/django.po, djangojs.po   # 13 locales
CHANGELOG.md                                  # Unreleased → Changed
```

**Structure Decision**: the existing Django monolith layout; no new apps or directories
beyond the three test files and one migration.

## Phasing (input to /speckit-tasks)

The phases follow the spec's priorities. Each is independently shippable.

1. **P1 — Name and logo** (US1):
   - assets and manifest;
   - fallbacks and template text;
   - Python and JS strings, API docs, bot label, doc-link removal;
   - translations;
   - brand guard test.
2. **P2 — Palette** (US2):
   - Canopi theme and data migration;
   - colour remap of fallbacks, CSS and Tailwind config;
   - dark-mode navy;
   - charts series;
   - palette and migration tests;
   - visual check in light and dark.
3. **P3 — Palette reference** (US3): promote `palette.md` to the documented reference.
   Link it from `CLAUDE.md` and the theme model docstring.

## Complexity Tracking

No constitution violations to justify.
