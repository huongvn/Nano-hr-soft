---
description: "Task list for the Canopi rebrand and colour palette"
---

# Tasks: Canopi Rebrand and Colour Palette

**Input**: design documents in `specs/001-ui-style/`. Required: `plan.md`, `spec.md`.
Also: `research.md`, `data-model.md`, `contracts/`, `quickstart.md`, `palette.md`.

**Tests**: required. Constitution v1.1.0 Principle II makes them non-negotiable. Within
each story the tests are written first and MUST fail before implementation starts.

**Organization**: tasks are grouped by user story (US1 = name and logo, P1; US2 =
palette, P2; US3 = palette reference, P3).

**Conventions**:

- Run tests with
  `docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 python manage.py test <labels> --noinput`.
- One-off tooling lives in `specs/001-ui-style/tools/` and is not shipped.
- "Internal names stay" (FR-017; `contracts/external-surfaces.md`) applies everywhere:
  - do NOT rename modules, URL paths, static file paths, the `X-Horilla-*` headers,
    `"product": "horilla"` in `/health/`, the stored `"Horilla Bot"` username, or
    `HORILLA_*` settings;
  - do NOT edit code comments that merely mention Horilla.

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

**Purpose**: make the source artwork and tooling available.

- [X] T001 Commit the owner-supplied artwork as the canonical brand source in
  `canopi-logo/`. Keep the files unchanged.
- [X] T002 [P] Create `specs/001-ui-style/tools/` containing `README.md`. It says which
  tool produced which file and how to re-run it, so derived assets are regenerated, not
  hand-edited (contracts/brand-assets.md, "Rules").
- [X] T003 [P] Inter SemiBold for the wordmark outlines comes from the variable webfont the app already ships, `horilla_theme/static/cdn/googleapi/webfonts/UcCo3FwrK3iLTcviYwY.woff2` (latin, OFL 1.1), instanced at wght=600 by fontTools inside `specs/001-ui-style/tools/build_wordmark.py`. No font file is stored or committed (changed from the original plan to store a TTF; see tools/README.md).

---

## Phase 2: Foundational (blocking prerequisites)

**Purpose**: one source of truth for the brand name and palette, used by code, tests
and the theme data.

- [X] T004 Create `horilla_theme/brand.py` with:
  - `BRAND_NAME = "Canopi"`;
  - `PALETTE`: a dict of the primary / accent / neutral scales from `palette.md`;
  - `LIGHT_ROLES` and `DARK_ROLES`: (fg, bg, minimum ratio) tuples copied from the
    "Roles" tables in `palette.md`;
  - `CANOPI_THEME`: the 27 `HorillaColorTheme` field values exactly as listed in
    `data-model.md`;
  - `LEGACY_TO_CANOPI`: the old→new hex map from the `data-model.md` "Static colour
    mapping" table (case-insensitive keys);
  - `contrast_ratio(fg, bg)`, implementing the WCAG 2.1 relative-luminance formula.

  No Django model imports, so tests and migrations can import it.
- [X] T005 [P] Unit-test `contrast_ratio` against known pairs in
  `horilla_theme/tests/test_brand_module.py`. Known pairs:
  - `#000000`/`#ffffff` → 21.0;
  - `#4661dd`/`#ffffff` → 5.23 (±0.01);
  - `#5271ff`/`#ffffff` → 4.07 (±0.01).

**Checkpoint**: `python manage.py test horilla_theme.tests.test_brand_module` passes.

---

## Phase 3: User Story 1 — Employees and admins see Canopi, not Horilla (P1) 🎯 MVP

**Goal**: every user-visible name, title, logo, email, export, API-doc title and
translation says Canopi (FR-001…FR-009, FR-016–FR-018).

**Independent Test**: `test_brand_guard` passes. The quickstart §3 steps 1, 4 and 5
show Canopi only. The SC-001 crawl finds 0 visible "Horilla".

### Tests for User Story 1 (write first; they MUST fail now)

- [X] T006 [P] [US1] Write `horilla_theme/tests/test_brand_guard.py`,
  `StaticBrandScanTests`. It scans for `\bHorilla\b` in user-facing source text and
  fails listing `file:line`. The scan covers:
  - (a) `{% trans %}` / `{% blocktrans %}` strings and visible text nodes or
    `alt=`/`title=`/`placeholder=` attributes in every `*.html` under `templates/`,
    `*/templates/` and `static/auth/`. It skips `{% comment %}` blocks, `<!-- -->`
    comments, `{% url %}`/`{% static %}` arguments and `{% include %}` paths.
  - (b) string literals passed to `_()`, `gettext*()`, `gettext_lazy()`, plus
    `subject=`, `title=`, `help_text=`, `verbose_name=` and `"product_name"` values in
    `*.py`, excluding `migrations/` and `tests/`.
  - (c) `gettext('…')` calls in `static/build/js/*.js` and `static/index/*.js`.

  Allow-list exactly the contract names in `contracts/external-surfaces.md` ("Must NOT
  change").
- [X] T007 [P] [US1] In the same file, write `RenderedBrandTests` (test client, all
  modules installed). Assert `(?i)horilla` is absent from the visible text and `<title>`
  of:
  - `/login/`, `/forgot-password/` (or the reset route), the 404 page and
    `/initialize-database/`;
  - for a superuser, the dashboard `/`, `/employee/employee-view/` and
    `/settings/system-preferences-view/`;
  - `/api/swagger/?format=openapi` (`info.title == "Canopi API"`, no `termsOfService`,
    no `contact`).

  Strip `href`/`src` attribute values before matching (FR-017 allows internal paths).
- [X] T008 [P] [US1] Write `report/tests/test_brand_in_exports.py`. Assert that:
  - the report-subscription email subject starts `[Canopi]`;
  - the async-export ready/failed subjects say "Canopi report";
  - the exported workbook `props.creator`/`props.title` and the "product" cell contain
    "Canopi" and not "Horilla".

  Build these with the existing report test fixtures.
- [X] T009 [P] [US1] Write `horilla_audit/tests/test_bot_label.py`. Assert that:
  - `activity_feed` renders a missing or system actor as "Canopi Bot";
  - the avatar URL uses `name=Canopi+Bot`;
  - `HorillaUser.objects.filter(username="Horilla Bot")` lookups in `base/scheduler.py`
    are unchanged (grep-style assertion on the source).

### Implementation for User Story 1

**Assets** (contracts/brand-assets.md):

- [X] T010 [P] [US1] Write `specs/001-ui-style/tools/build_wordmark.py`. It:
  - composes `canopi-wordmark.svg` from the three paths in `canopi-logo/logo.svg` plus
    the text "Canopi", set in Inter SemiBold (T003) and converted to outlined paths with
    `inkscape --export-text-to-path`;
  - writes a dark variant where the navy fills (`#01071d`) become `#e7eaf4`;
  - exports PNGs with Inkscape at exactly 200×54 → `static/images/ui/auth-logo.png` and
    1006×274 → `static/images/ui/horilla-logo.png`;
  - exports the dark 200×54 → `static/images/ui/canopi-wordmark-dark.png`.
- [X] T011 [P] [US1] Write `specs/001-ui-style/tools/build_marks.py`. It exports the mark
  from `canopi-logo/logo.svg` to:
  - `static/images/ui/horilla-sticker-round.png`: 900×900, mark centred on white with
    12% padding;
  - `horilla_theme/static/horilla_theme/assets/img/horilla-logo.png`: 500×528, mark
    centred, transparent;
  - `horilla_theme/static/horilla_theme/assets/img/logo.svg`: the mark scaled into the
    existing `0 0 75 58` viewBox, centred.
- [X] T012 [US1] Run T010 and T011. Commit the regenerated files.

  Then copy `favicon.ico`, `favicon-16x16.png`, `favicon-32x32.png`,
  `apple-touch-icon.png`, `android-chrome-192x192.png`, `android-chrome-512x512.png`
  and `favicon.svg` from `canopi-logo/` to `static/favicons/`. `apple-touch-icon.png`
  already existed and is replaced (the research inventory first called it missing; it was not).

  Confirm each PNG's pixel size matches the contract table.
- [X] T013 [US1] Create `static/favicons/site.webmanifest` with:
  - `"name": "Canopi"`, `"short_name": "Canopi"`, `"theme_color": "#4661dd"`,
    `"background_color": "#ffffff"`, `"display": "standalone"`;
  - icons `/static/favicons/android-chrome-192x192.png` and `-512x512.png`.

  Add `<link rel="manifest">` and `<link rel="icon" type="image/svg+xml" href="{% static 'favicons/favicon.svg' %}">`
  to the `<head>` of `horilla_theme/templates/index.html` and
  `horilla_theme/templates/login.html`.

**Product-name fallbacks and template text:**

- [X] T014 [US1] In `base/context_processors.py` `white_labelling_company()`, replace
  both `"Horilla"` fallbacks with `BRAND_NAME` from `horilla_theme.brand`. The company
  name still wins when `WHITE_LABELLING` is on (FR-009).
- [X] T015 [P] [US1] Replace visible "Horilla" / "Horilla HRMS" / "Horilla HR" with
  "Canopi" in the first-run and error pages:
  - `templates/initialize_database/horilla_user.html`, `horilla_user_signup.html`,
    `horilla_company.html`, `horilla_department.html`, `horilla_job_position.html`;
  - the `horilla_theme/templates/initialize_database/` copies of the same;
  - `templates/403.html`, `templates/404.html`, `templates/405.html`.

  Keep the `{% trans %}` tags.
- [X] T016 [P] [US1] Replace visible "Horilla" text and logo `alt` text with "Canopi" in
  the auth and loader pages:
  - `templates/login.html`, `templates/demo_database/animation_load_data.html`;
  - `base/templates/base/auth/password_change_form.html`, `username_change_form.html`,
    `two_factor_auth.html`;
  - `static/auth/login.html`, `static/auth/reset.html`, `static/auth/forgot-password.html`
    (`<title>`).
- [X] T017 [P] [US1] Replace visible "Horilla" text with "Canopi" in the app chrome and
  settings:
  - `horilla_theme/templates/horilla_theme/components/sidebar.html` (version tooltip →
    "Canopi version");
  - `base/templates/base/settings/system_preferences.html` and
    `horilla_theme/templates/base/settings/system_preferences.html`;
  - `base/templates/base/setup_checklist_banner.html` ("Get started with Canopi");
  - `master_import/templates/master_import/base.html`;
  - `whatsapp/templates/whatsapp/credentials_view.html`;
  - `horilla_theme/templates/settings/linkedin/linkedin_setting_section.html`;
  - `horilla_meet/templates/gmeet_credentials/gmeet_rules_tab.html`.
- [X] T018 [P] [US1] Replace `|default:"Horilla"` with `|default:"Canopi"` in the public
  careers pages:
  - `horilla_theme/templates/candidate/application_form.html`;
  - `horilla_theme/templates/recruitment/open_recruitments.html`;
  - `recruitment/templates/candidate/success.html`;
  - `recruitment/templates/survey/candidate_survey_form.html`.

**Python and JS strings:**

- [X] T019 [P] [US1] In `report/delivery.py`, `report/async_export.py`,
  `report/export.py` and `report/views/standard_reports.py`, change user-facing strings
  to Canopi. This covers:
  - the subjects `[Canopi] …`, "Canopi report ready / failed: …";
  - "Attached is your scheduled Canopi report:";
  - the product line "Canopi · Standard Reports";
  - the workbook `creator`/`title` fallbacks "Canopi" / "Canopi Report";
  - the footnote "…aggregated server-side from Canopi source data."

  Keep the `X-Horilla-*` headers in `report/pivot_limits.py`.
- [X] T020 [P] [US1] Change the displayed actor label to `_("Canopi Bot")` and the avatar
  URL to `?name=Canopi+Bot` in:
  - `horilla_audit/activity_feed.py`, `horilla_audit/methods.py`,
    `horilla_views/history_methods.py`;
  - wherever the actor is the user with username `"Horilla Bot"`, render "Canopi Bot".

  Do NOT change the `filter(username="Horilla Bot")` lookups or
  `base/management/commands/createhorillauser.py` (research R3).
- [X] T021 [P] [US1] Change the user-facing strings to Canopi in:
  - `base/dashboard.py:225` (mail-server hint);
  - `base/sidebar.py:782` (import hint);
  - `master_import/datasets/base.py:66` (`hint_create`);
  - `whatsapp/models.py:29` (help text);
  - `recruitment/views/views.py:3523` (company-name fallback).
- [X] T022 [P] [US1] In `static/build/js/dashboardDriver.js`, change
  `gettext('Horilla dashboard section')` → `gettext('Canopi dashboard section')` and
  `'Horilla Hr Apps…'` → `'Canopi apps…'`.
- [X] T023 [US1] In `horilla_api/urls.py` `openapi.Info`, set `title="Canopi API"` and
  remove the `terms_of_service` and `contact` arguments (contracts/external-surfaces.md).

**Documentation links (FR-016, research R7):**

- [X] T024 [US1] Remove every `{{ DOC_BASE_URL }}…` link and every direct `horilla.com`
  link in the files below:
  - Delete `data-doc-url` attributes and "Learn more"/doc anchors.
  - Keep the `oh-info` icon and its `title` tooltip where one exists. Otherwise remove
    the icon wrapper too, so no empty control remains.

  Files:
  - `attendance/templates/attendance/settings/attendance_rule.html`;
  - `base/templates/announcement/expiry_day.html`;
  - `base/templates/base/audit_tag/employee_account_block_unblock.html`;
  - `base/templates/base/mail_server/mail_server.html`;
  - `employee/templates/settings/encashment_settings.html`;
  - `horilla_meet/templates/gmeet_credentials/gmeet_rules_tab.html`;
  - `horilla_theme/templates/base/audit_tag/employee_account_block_unblock.html`;
  - `horilla_theme/templates/base/settings/date_time_format_section.html`;
  - `horilla_theme/templates/initialize_database/horilla_user_signup.html`;
  - `horilla_theme/templates/login.html`;
  - `horilla_theme/templates/offboarding/settings/settings.html`;
  - `horilla_theme/templates/recruitment/settings/settings.html`;
  - `horilla_theme/templates/settings/encashment_settings.html`;
  - `horilla_theme/templates/settings/linkedin/linkedin_setting_section.html`;
  - `leave/templates/leave/settings/leave_rules.html`;
  - `offboarding/templates/offboarding/settings/offboarding_rules.html`;
  - `offboarding/templates/offboarding/settings/settings.html`;
  - `recruitment/templates/candidate/self_login.html`;
  - `recruitment/templates/recruitment/settings/settings.html`;
  - `templates/initialize_database/horilla_user_signup.html`;
  - `templates/login.html`;
  - `whatsapp/templates/whatsapp/credentials_view.html`;
  - `leave/filters.py`.

  Leave the `DOC_BASE_URL` setting and context processor in place.
- [X] T025 [P] [US1] Remove the horilla.com links from the seeded demo announcements and
  help text in `base/demo_data/modules/employee_lifecycle.py`, `base/demo_roles.py` and
  `base/management/commands/create_branch_demo_fixtures.py`. They become visible data
  when demo data is loaded.
  **Outcome**: no change needed. The demo files hold no documentation links, only `@horilla.com` fixture e-mail keys. Those identify rows in the bundled demo fixtures, so changing them would break demo loading (data, not product text; spec Edge Cases).

- [X] T026 [P] [US1] Replace placeholder sample addresses such as `adam.luis@horilla.com`
  with `adam.luis@example.com` wherever they appear in forms or `placeholder=` attributes
  (FR-008). Find them with `grep -rn '@horilla.com' --include=*.py --include=*.html`.

**Translations (FR-005, research R8):**

- [X] T027 [US1] Regenerate the catalogues:
  `python manage.py makemessages -a --ignore=static/build/* --ignore=static/images/ionicons/*`
  and `python manage.py makemessages -a -d djangojs` (same ignores). This adds the new
  Canopi msgids and marks the old ones obsolete.
  **Outcome (deviation)**: `makemessages` was trialled on `de` and added ~31k unrelated lines, because the upstream catalogues are far behind the code. It was reverted. The catalogues are instead rewritten in place by `tools/rebrand_po.py` (T028), using the same rules as the source edits. Every new msgid was spot-checked against the source strings.

- [X] T028 [US1] Write `specs/001-ui-style/tools/rebrand_po.py` and run it on every
  `horilla/locale/*/LC_MESSAGES/django.po` and `djangojs.po`:
  - For each entry whose new msgid is the old msgid with Horilla→Canopi, carry the old
    msgstr over with `Horilla`→`Canopi` substituted, and clear the `fuzzy` flag.
  - Then drop the obsolete `#~` entries that mention Horilla.

  Report per-locale counts.
- [X] T029 [US1] Run `python manage.py compilemessages`; it must exit 0. Then confirm
  `grep -c '\bHorilla\b' horilla/locale/*/LC_MESSAGES/*.po` is 0 on msgid/msgstr lines.
  Do not commit `.mo` files (they are gitignored and built in the image).

**Checkpoint**: T006–T009 pass. Quickstart §3 steps 1, 4 and 5 show Canopi only. US1
is shippable on its own; colours are still coral.

---

## Phase 4: User Story 2 — Colours derived from the Canopi logo (P2)

**Goal**: one documented Canopi palette, applied in the light and dark themes, AA
contrast everywhere (FR-010…FR-015).

**Independent Test**: `test_canopi_palette` and `test_canopi_theme_migration` pass.
Quickstart §3 steps 2–3 and §5 look right. A grep for the legacy hexes returns 0 in
shipped CSS and templates.

### Tests for User Story 2 (write first; they MUST fail now)

- [X] T030 [P] [US2] Write `horilla_theme/tests/test_canopi_palette.py`.
  - For every entry in `brand.LIGHT_ROLES` and `brand.DARK_ROLES`, assert
    `contrast_ratio(fg, bg) >= minimum` (4.5 for text, 3.0 for boundaries and focus).
  - Assert `CANOPI_THEME["primary_500"] == "#5271ff"` and
    `CANOPI_THEME["dark_600"] == "#01071d"`.
  - Assert mint (any step ≤ 700) and `primary_500` are not used as text on white
    anywhere in `LIGHT_ROLES` ("Never use mint … as text on white").
- [X] T031 [P] [US2] Write `LegacyColourScanTests` in the same file. Assert that no key
  of `brand.LEGACY_TO_CANOPI` (case-insensitive) appears in:
  - `horilla_theme/static/horilla_theme/assets/css/*.css`, `tailwind.config.js`;
  - `static/build/css/style.min.css`, `static/index/index.js`,
    `report/static/report/css/pivot_explorer.css`;
  - any `*.html` under `templates/` or `*/templates/`;
  - `report/chart_render.py`, `report/export.py`, `project/models.py`,
    `payroll/forms/component_forms.py`, `employee/static/cbv/employee_view/actions.js`.

  Exception: the "Coral Red Theme" entry in `horilla_theme/models.py` `THEMES_DATA`,
  which keeps its values.
- [X] T032 [P] [US2] Write `horilla_theme/tests/test_canopi_theme_migration.py` using
  `django.test.TransactionTestCase` with `MigrationExecutor`:
  - **Forward**: migrate to `0002` and seed the 13 themes, with "Coral Red Theme
    (Default)" as default and one `CompanyTheme` pointing at "Ocean Blue Theme". Then
    migrate to `0003`. Assert that:
    - exactly one default exists and it is "Canopi" with the `data-model.md` values;
    - Coral is renamed to "Coral Red Theme" and is not the default;
    - the `CompanyTheme` row is unchanged.
  - **Backward**: migrate back to `0002`. Assert that Coral is the default with its old
    name and that the Canopi row is gone.
  - **Repeat** the backward run with a `CompanyTheme` that references Canopi. Assert
    Canopi is kept as non-default.

### Implementation for User Story 2

**Theme data:**

- [X] T033 [US2] In `horilla_theme/models.py` `THEMES_DATA`:
  - insert a first entry `{"name": "Canopi", "description": "Canopi brand palette (navy,
    blue, mint)", "is_default": True, **brand.CANOPI_THEME}`;
  - rename "Coral Red Theme (Default)" to "Coral Red Theme" and set its
    `"is_default": False`;
  - update the class docstring at `horilla_theme/models.py:426` to say "Canopi".
- [X] T034 [US2] Create the data migration
  `horilla_theme/migrations/0003_canopi_default_theme.py`, with
  `RunPython(forward, backward)` and the dependency `("horilla_theme", "0002_…")`. Its
  behaviour is the "State transitions" in `data-model.md`. It uses
  `apps.get_model("horilla_theme", "HorillaColorTheme")` and the values from
  `horilla_theme.brand.CANOPI_THEME` (copied as a literal dict into the migration, so
  later palette edits do not change history). It must not touch `CompanyTheme` rows.

**Colour remap** (research R5, data-model "Static colour mapping"):

- [X] T035 [US2] Write `specs/001-ui-style/tools/remap_colours.py`. It:
  - takes an explicit file list;
  - replaces each `LEGACY_TO_CANOPI` hex, case-insensitively, keeping the original
    letter case style;
  - prints a per-file count;
  - refuses to touch `horilla_theme/models.py` or migrations;
  - lists `hsl(8…` and `rgba(229, 79, 56…` / `rgb(229,79,56)` coral occurrences for
    manual review without changing them.
- [X] T036 [US2] Run T035 on the theme layer: `tailwind.css`, `global.css`,
  `v1_styles.css`, `onboarding.css`, `dark.css` in
  `horilla_theme/static/horilla_theme/assets/css/`, plus
  `horilla_theme/static/horilla_theme/assets/js/tailwind.config.js` (including the
  `brand`, `primary`, `secondary` and `dark` keys). Review the diff.
- [X] T037 [US2] Run T035 on the theme templates, which covers the fallbacks:
  - `horilla_theme/templates/index.html`;
  - `horilla_theme/templates/horilla_theme/components/header_scripts.html`, `header.html`,
    `sidebar.html`;
  - `horilla_theme/templates/login.html`, `forgot_password.html`, `reset_password.html`;
  - every other `horilla_theme/templates/**/*.html` listed by
    `grep -rli 'e54f38|ce4732|ac3b2a|672419|f7c8c1|fbe5e1|fcedeb|fef6f5|fff5f1|501c14|190906'`.

  Review the diff.
- [X] T038 [US2] Run T035 on the remaining templates and assets with legacy hexes:
  - `templates/`, `base/templates/`, `employee/templates/`, `attendance/templates/`,
    `leave/templates/`, `biometric/templates/`, `asset/`, `helpdesk/`, `offboarding/`,
    `onboarding/`, `payroll/`, `pms/`, `project/`, `recruitment/` templates;
  - `master_import/templates/`, `horilla_views/templates/`, `horilla_widgets/templates/`;
  - `whatsapp/templates/`, `static/build/css/style.min.css`, `static/index/index.js`,
    `report/static/report/css/pivot_explorer.css`,
    `employee/static/cbv/employee_view/actions.js`.

  Review the diff.
- [X] T039 [US2] Run T035 on the Python files that hold colours:
  - `report/chart_render.py`, `report/export.py` (export header fills);
  - `project/models.py`, `payroll/forms/component_forms.py` (default colours).

  Then resolve by hand every `hsl(8…`/rgb coral occurrence that T035 listed, mapping
  each to the same role in `data-model.md`.

**Dark mode and logo** (FR-015):

- [X] T040 [US2] In `horilla_theme/static/horilla_theme/assets/css/dark.css`, replace the
  neutral literals per `data-model.md` "Dark-mode neutrals":
  - `#000000` / `#000` page background → `#01071d`;
  - `#333333` / `#333`-family panels → `#0f1631`;
  - `#bbbbbb` → `#a3aac2`;
  - white body text → `#e7eaf4`;
  - panel borders → `#262d4a`, and control borders → `#68708f`.

  Keep the `var(--primary-*)` references. Spot-check the 636 lines for any remaining
  pure black or grey.
- [X] T041 [US2] Show the dark wordmark on dark surfaces. In
  `horilla_theme/templates/horilla_theme/components/sidebar.html` and
  `horilla_theme/templates/login.html`, where the default `auth-logo.png`/`logo.svg` is
  used (not a company icon), add a `body.dark`/`.dark` rule or `<picture>` that swaps in
  `static/images/ui/canopi-wordmark-dark.png`. The dark-ring mark is the inline variant
  from T011.
- [X] T042 [US2] Set the dashboard chart series to the palette order from `palette.md`:
  `#5271ff`, `#54ab79`, `#f59e0b`, `#2e4199`, `#e0567a`, `#5b6483`. Apply it wherever a
  series colour array is defined:
  - `templates/dashboard.html`;
  - `employee/templates/employee/dashboard.html`;
  - `attendance/templates/attendance/dashboard.html`;
  - `leave/templates/leave/dashboard.html`;
  - `report/chart_render.py`.

  Find the arrays with `grep -n "backgroundColor\|colors:\|COLORS"`.
- [X] T043 [US2] Restart web and apply the migration. Then do the visual check in
  quickstart §3 steps 2–3 and §5 in light and dark, using the ui-ux-pro-max pre-delivery
  checklist (`.claude/skills/ui-ux-pro-max/references/pro-rules.md`). Record any role
  that looks off in `specs/001-ui-style/visual-check.md`, fix it, and re-run T030–T031.

**Checkpoint**: T030–T032 pass. No legacy hex remains in shipped CSS or templates. The
light and dark themes match `palette.md`.

---

## Phase 5: User Story 3 — Palette documented for future screens (P3)

**Goal**: one place that answers "which colour for X" in either theme.

**Independent Test**: someone new styles a primary button and a status badge from the
reference alone, and the result matches existing screens.

- [X] T044 [US3] Promote `specs/001-ui-style/palette.md` to the maintained reference at
  `horilla_theme/BRAND.md`. It covers the brand name, logo usage (light/dark), the
  scales, the light and dark role tables with ratios, the chart order, and the
  "never use" rules. State that `horilla_theme/brand.py` is the machine-readable source
  and must match it.
- [X] T045 [P] [US3] Point readers at `horilla_theme/BRAND.md` from:
  - the `HorillaColorTheme` docstring;
  - the top of `horilla_theme/brand.py`;
  - the local `CLAUDE.md` "Useful facts". `CLAUDE.md` is gitignored, so this is a local
    edit only.

---

## Phase 6: Polish & cross-cutting

- [X] T046 Add to `CHANGELOG.md` under `## [Unreleased]` → `### Changed`:
  - the product shows as Canopi, with a new logo and favicon;
  - the default colour theme is Canopi; companies that picked a theme keep it, and
    Coral Red stays selectable;
  - dark mode uses the navy palette;
  - documentation links to horilla.com were removed;
  - the API docs title is "Canopi API".

  Upgrading: run `migrate` (`horilla_theme` 0003).
- [X] T047 Run the formatting gates on every changed `.py` file:
  - `uvx ruff@0.16.5 check .`;
  - `uvx --from black==24.4.2 black --check <files>`;
  - `uvx --from isort==5.13.2 isort --check-only --profile black <files>`.

  Fix and re-run until clean.
- [X] T048 Run the full suites for every touched app with all modules installed:
  `horilla_theme report horilla_audit horilla_views base employee attendance leave master_import horilla_api horilla`.
  Also run a startup check with `HORILLA_DISABLED_APPS` set
  (constitution Principle I).
  **Outcome**: 2,725 tests (US2 run: 21 apps) plus 802 tests (apps changed in US3/Polish) pass with all modules installed; startup check with `HORILLA_DISABLED_APPS` set: `manage.py check` clean, no pending migrations.
- [X] T049 Run the SC-001 sweep from quickstart §4: the rolled-back admin crawl with all
  modules installed, grepping visible text and `<title>` for `(?i)horilla`, excluding
  the machine contracts. Record the result in `specs/001-ui-style/visual-check.md`.
  **Outcome**: three runs (see visual-check.md). Runs 1–2 found brand text the source scan had missed: permission labels, lower-case help text, `load_data` defaults, app display names, model pickers. All fixed with guard tests. Run 3: only raw admin audit-log payloads remain (FR-017).
- [X] T050 Run every step of `quickstart.md`. Commit on `001-ui-style` with
  `[UPDT] HORILLA_THEME: Rebrand to Canopi with a logo-derived palette`.

  Only when the owner asks: push and open the PR with `--base develops`, never `main`.
  Paste the T047–T049 outputs into the PR, because CI does not run on `develops` yet.

  **Outcome**: quickstart §1, §2 and §4 were run. §3 was done in T043 plus the live check of `/api/swagger/?format=openapi` (title "Canopi API", no terms or contact). §5 (theme picker) is covered by the existing `horilla_theme` view tests and `test_canopi_theme_migration`; it was not clicked by hand. Not pushed; no PR (owner has not asked).
---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (T001–T003)**: no dependencies.
- **Foundational (T004–T005)**: after Setup. Blocks US1 (T014 uses `BRAND_NAME`) and US2
  (everything uses `brand.py`).
- **US1 (T006–T029)**: after Foundational. Independent of US2.
- **US2 (T030–T043)**: after Foundational. Can run alongside US1, but T041 needs the dark
  wordmark from T010/T012.
- **US3 (T044–T045)**: after US2 (it documents the applied palette).
- **Polish (T046–T050)**: after the stories being shipped.

### Within stories

- The tests (T006–T009, T030–T032) are written first and fail.
- Assets: T010/T011 → T012 → T013.
- Translations: T027 → T028 → T029, after all source-string tasks T015–T022.
- Remap: T035 → T036 → T037 → T038 → T039.
- T043 comes last in US2.

### Parallel opportunities

- **Setup**: T002 ∥ T003.
- **US1 tests**: T006 ∥ T007 ∥ T008 ∥ T009.
- **US1 assets and text**: T010 ∥ T011 ∥ T015 ∥ T016 ∥ T017 ∥ T018 ∥ T019 ∥ T020 ∥ T021
  ∥ T022 ∥ T025 ∥ T026. All touch different files.
- **US2 tests**: T030 ∥ T031 ∥ T032.
- **US3**: T045 runs in parallel after T044.

### Parallel example: User Story 1

```text
Batch A (tests): T006, T007, T008, T009
Batch B (assets + strings): T010, T011, T015, T016, T017, T018, T019, T020, T021, T022
Then: T012 → T013 → T014 → T023 → T024 → T027 → T028 → T029
```

## Implementation Strategy

- **MVP = US1**: name, logo, emails, exports, API title, translations and doc-link
  removal. It is shippable with coral colours still in place, and it delivers the
  rebrand itself.
- **Increment 2 = US2**: palette and dark mode, behind the data migration. It can be
  merged to `develops` separately after US1.
- **Increment 3 = US3**: the reference doc.
- Each increment ends with its checkpoint tests green and the local gates (T047/T048)
  green before any PR to `develops`.
