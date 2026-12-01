# Feature Specification: Canopi Rebrand and Colour Palette

**Feature Branch**: `001-ui-style`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Rebrand the app from Horilla to Canopi. (1) Replace every
user-visible "Horilla" name and text (page titles, login page, sidebar/header, footer,
emails, notifications, PDF/exports, API docs title, translations, favicon/app icons) with
"Canopi", using the Canopi logo set in canopi-logo/ (logo.svg mark: navy #01071d, blue
#5271ff, mint #77f2a1; favicons, apple-touch-icon, webmanifest). (2) Choose a UI colour
palette that fits the logo (primary, accent, neutrals, status colours, light/dark) and
apply it across the interface, keeping text readable (WCAG AA contrast). Work happens on
branch 001-ui-style."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Employees and admins see Canopi, not Horilla (Priority: P1)

Anyone using the product (an employee checking in, a manager approving leave, an admin
configuring settings) sees the Canopi name and the Canopi logo everywhere the product
identifies itself:

- the browser tab title and icon;
- the login, password-reset and first-run pages;
- the header and sidebar;
- page footers;
- emails and in-app notifications;
- exported files and PDFs;
- the API documentation title;
- the home-screen icon when the site is installed on a phone.

The word "Horilla" never appears to them.

**Why this priority**: the product is being offered under the Canopi brand. A single
visible "Horilla" undermines that and confuses customers about whose product they are
using. This story alone delivers a shippable rebrand.

**Independent Test**: sign in as an admin and as a regular employee in each supported
language. Visit every top-level menu page, trigger a notification and an email, export a
report, and open the API docs. Search everything rendered for "Horilla", case-insensitive;
nothing is found. The Canopi logo and favicon show in all the places listed above.

**Acceptance Scenarios**:

1. **Given** a signed-out visitor, **When** they open the site, **Then** the tab title,
   favicon, login page logo and login page text show Canopi and no Horilla text or logo.
2. **Given** a signed-in user, **When** they browse any page, **Then** the header,
   sidebar, page titles and footer show Canopi branding only.
3. **Given** an event that sends an email or notification (e.g. a leave request),
   **When** the recipient reads it, **Then** the sender name, subject and body refer to
   Canopi, never Horilla.
4. **Given** a user who exports a report or downloads a PDF, **When** they open the
   file, **Then** any product name or logo in it is Canopi.
5. **Given** the interface switched to any shipped language, **When** the user browses,
   **Then** translated strings also say Canopi.
6. **Given** a phone user who adds the site to their home screen, **When** the icon is
   created, **Then** it uses the Canopi icon and the app name Canopi.
7. **Given** the white-labelling option is turned on for a company, **When** a user of
   that company browses, **Then** the company's own name is shown as today. Where no
   company name applies, the fallback is Canopi, not Horilla.

---

### User Story 2 - The interface uses colours derived from the Canopi logo (Priority: P2)

Every screen uses a colour palette built from the Canopi logo, so the product looks
like one consistent Canopi product rather than Horilla with a new logo. The palette has:

- a primary colour, from the logo blue, for main actions, links and active navigation;
- an accent colour, from the logo mint, for highlights and success states;
- a dark neutral, from the logo navy, for text and dark surfaces;
- tints and shades of each;
- status colours (success, warning, danger, info) that sit well beside them.

The palette covers both the existing light theme and the existing dark theme.

**Why this priority**: colour is the second most visible part of a brand after the name
and logo. It comes after P1 because a correct name and logo with the old colours is
still shippable, while new colours with the old name are not.

**Independent Test**:

- Open a representative set of screens in both light and dark themes: login, dashboard,
  employee list, employee profile, attendance, leave, settings, a modal form and a
  confirmation dialog.
- Confirm the old Horilla colours are gone and the documented Canopi palette is used for
  the same roles everywhere.
- Measure contrast for text and controls.

**Acceptance Scenarios**:

1. **Given** the light theme, **When** a user views any screen, **Then** primary buttons,
   links, active menu items and focus rings use the Canopi primary colour, and
   success/positive states use the Canopi accent or the success status colour.
2. **Given** the dark theme, **When** a user views the same screens, **Then** the palette
   uses the dark-theme counterparts and all text remains readable.
3. **Given** any normal-size text on its background, in either theme, **When** contrast
   is measured, **Then** it is at least 4.5:1. Large text and UI component boundaries are
   at least 3:1.
4. **Given** a status shown by colour (e.g. approved / rejected / pending), **When** a
   user with colour-vision deficiency views it, **Then** the status is still
   distinguishable because it also has a label or icon.
5. **Given** charts on dashboards, **When** they render, **Then** their series colours
   come from the same palette and stay distinguishable from one another.

---

### User Story 3 - The palette is documented so future screens stay on-brand (Priority: P3)

A developer or designer adding a screen later can look up the Canopi palette in one
place and see each colour's name, value, intended role, and light/dark variant. They use
those roles instead of picking raw colours.

**Why this priority**: it does not change what users see today, but without it new
screens drift off-brand and the rebrand erodes.

**Independent Test**: a person who did not work on this feature styles a new button and
a new status badge using only the palette reference, and the result matches the existing
screens.

**Acceptance Scenarios**:

1. **Given** the palette reference, **When** someone needs the colour for a primary
   action, a danger action, body text or a page background in either theme, **Then**
   they find exactly one defined answer for each.

---

### Edge Cases

- **Data that contains "Horilla"**: user-entered or imported records (company names,
  email templates, announcements, historical notification text) are left unchanged;
  only product text is rebranded.
- **Cached old assets**: browsers that cached the Horilla favicon or stylesheet show the
  new ones after an ordinary reload, without users clearing their cache.
- **Very small icon sizes**: the logo mark at 16×16 px stays recognisable, using the
  supplied favicon sizes rather than scaled-down large images.
- **Logo on dark surfaces**: the navy part of the mark has almost no contrast on dark
  backgrounds. Wherever the logo sits on a dark surface (dark theme header, dark login
  panel), a variant that stays visible is used.
- **Missing translations**: in a language whose catalogue is not yet updated, the
  fallback text must still say Canopi, never Horilla.
- **Branded third-party screens**: email clients that block images still show the
  Canopi name in text.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Every product name, title and sentence shown to end users in the web
  interface MUST say "Canopi" where it said "Horilla". This includes page titles, login,
  password reset, first-run setup, header, sidebar, footer, tooltips, help text, empty
  states and error pages.
- **FR-002**: Emails and in-app notifications generated by the product (sender display
  name, subject, body, signature) MUST use "Canopi" instead of "Horilla".
- **FR-003**: Exported documents and generated files (PDFs, spreadsheets, report emails)
  MUST NOT carry the Horilla name or logo. Where a product brand appears, it MUST be
  Canopi.
- **FR-004**: The public API documentation pages MUST present the API as the Canopi API.
- **FR-005**: All shipped translation catalogues MUST say Canopi wherever the source
  text was rebranded, so no language shows Horilla.
- **FR-006**: The browser favicon, touch icon, home-screen/web-app icons and web-app
  manifest name MUST use the supplied Canopi logo set and the name "Canopi".
- **FR-007**: The Horilla logo image MUST NOT appear anywhere in the interface; the
  Canopi mark replaces it in every place it was shown.
- **FR-008**: Example values shown to users that contain the Horilla name (for example
  sample email addresses in form placeholders) MUST be replaced with neutral examples.
- **FR-009**: The white-labelling option MUST keep working. When it is on, the
  company's name is shown; the product-name fallback MUST be "Canopi".
- **FR-010**: The interface MUST use a single documented Canopi palette with defined
  roles:
  - primary, accent, neutral text and neutral surface;
  - borders;
  - success, warning, danger and info;
  - a light-theme and a dark-theme value for each role.

  The palette MUST be derived from the logo colours navy `#01071d`, blue `#5271ff` and
  mint `#77f2a1`.
- **FR-011**: Every place that today uses a Horilla brand colour MUST use the
  corresponding Canopi palette role instead, in both themes.
- **FR-012**: Text and essential UI elements MUST meet WCAG 2.1 AA contrast in both
  themes: 4.5:1 for normal text, 3:1 for large text and component boundaries.
- **FR-013**: Status MUST NOT be conveyed by colour alone; each coloured status also has
  a text label or icon.
- **FR-014**: Chart and graph series colours MUST come from the Canopi palette and
  remain mutually distinguishable.
- **FR-015**: The logo MUST remain visible on every background it is placed on, using
  an appropriate variant on dark surfaces.
- **FR-016**: Links that send users to Horilla's own website or documentation (help,
  "learn more" and documentation links) MUST be removed from the interface. Removing
  a link MUST NOT leave an empty button, icon or gap where it was.
- **FR-017**: The rebrand applies only to what end users can see or receive.
  Internal code, module and file names, URL paths and stored data structures keep
  their current names, so existing installations upgrade without any data migration.
- **FR-018**: Copyright and licence notices required by the LGPL v2.1 licence (the
  licence file and source-file notices) MUST be preserved. They are legal notices, not
  branding, and are not shown in the product interface.

### Key Entities

- **Brand asset set**: the Canopi logo mark (vector), favicons at each size, touch icon,
  web-app icons and manifest.
- **Colour palette**: named roles, each with a light-theme value, a dark-theme value and
  an intended use.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A case-insensitive search for "Horilla" across all rendered pages, emails,
  notifications, exports and API docs reachable by an admin and by an employee returns
  0 matches. This covers every shipped language and excludes user-entered data.
- **SC-002**: 100% of the places that showed a Horilla logo or icon show the Canopi mark.
- **SC-003**: 100% of text/background pairs checked across the representative screen
  set meet WCAG AA contrast in both light and dark themes.
- **SC-004**: On a sample of 10 representative screens per theme, no colour outside the
  documented Canopi palette is used for brand-coloured elements.
- **SC-005**: A first-time viewer shown the login page and the dashboard identifies the
  product as "Canopi" in at least 9 out of 10 cases.
- **SC-006**: No existing workflow regresses: all existing automated tests pass and
  every top-level page still loads without error after the change.

## Clarifications

### Session 2026-12-01

- Q: Should the rebrand also rename internal code, module and database names?
  → A: No. Only user-visible text and assets change (FR-017).
- Q: What happens to links pointing to Horilla's website or documentation?
  → A: They are removed (FR-016).

## Assumptions

- The product name is exactly "Canopi" in every language. It is not translated.
- The logo files in `canopi-logo/` are final and owned by the product owner. No new logo
  artwork (e.g. a wordmark) is required. Where a wordmark is needed, the mark is shown
  next to the text "Canopi".
- The existing light and dark themes, layouts and components stay as they are; only
  their colours change. A redesign of layout, typography or spacing is out of scope.
- User-entered and historical data that mention Horilla are not rewritten.
- With documentation links removed, in-app help text and tooltips remain the only
  built-in guidance. A Canopi documentation site is out of scope for this feature.
- Internal names that contain "horilla" may still appear in a browser's address bar or
  page source (for example asset paths). FR-017 accepts this; SC-001 counts rendered
  page text, titles, emails and files, not URLs or source markup.
- Third-party library names that happen to contain the word, if any, are not shown to
  users and need no change.
- The separate mobile app is out of scope. The API it uses keeps working unchanged
  apart from its documentation title.
