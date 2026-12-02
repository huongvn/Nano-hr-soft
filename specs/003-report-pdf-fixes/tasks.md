---
description: "Task list for correcting the Standard Report PDFs"
---

# Tasks: Correct Standard Report PDFs

**Input**: `specs/003-report-pdf-fixes/`, which holds `spec.md`, `plan.md`, `research.md`
(R1–R6), `contracts/pdf-output.md` and `quickstart.md`.

**Tests**: required by constitution Principle II. Write each story's tests first and
watch them fail.

**Conventions**:

- Run tests with
  `docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 python manage.py test report --keepdb --noinput`.
- PDFs are read back with PyMuPDF (`fitz`) to check text, fonts and drawings.

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

- [X] T001 Copy `DejaVuSans.ttf` and `DejaVuSans-Bold.ttf` from the image
  (`/usr/share/fonts/truetype/dejavu/`) into `report/static/report/fonts/`. Add
  `report/static/report/fonts/LICENSE-DejaVu.txt` with the Bitstream Vera licence and
  the DejaVu public-domain notice (R1).

## Phase 2: Foundational (blocking)

- [X] T002 Create `report/tests/test_pdf_export_quality.py` with shared helpers:
  - a minimal report payload builder (title, period, KPIs, charts, table rows);
  - `pdf_text(response)`, `pdf_fonts(response)` and `pdf_drawings(response)`
    through `fitz`;
  - a context manager that makes `payroll/` static files unfindable, which simulates
    payroll being switched off.

---

## Phase 3: User Story 1 — Names read correctly (P1)

**Goal**: FR-001 and FR-002. **Independent Test**: export a PDF whose table holds
"Nguyễn Văn Hưởng" with payroll's static files unavailable. The text round-trips
exactly, and the font is DejaVu Sans.

- [X] T003 [US1] Tests in `report/tests/test_pdf_export_quality.py`:
  - the Vietnamese name round-trips, with and without payroll's static files;
  - the embedded fonts include DejaVuSans;
  - bold headings use DejaVuSans-Bold;
  - nothing resolves a path under `payroll/`.
- [X] T004 [US1] Point the PDF at the bundled face:
  - `horilla_theme/templates/report/standard_report_pdf.html`: `@font-face`
    "ReportSans" → `report/fonts/DejaVuSans.ttf`, plus a bold `@font-face` →
    `DejaVuSans-Bold.ttf`; update the comment;
  - `report/export.py`: `PDF_FONT_STATIC_PATH` → `report/fonts/DejaVuSans.ttf`;
    update the comment;
  - `report/tests/test_report_execution.py`: update the comment that cites Poppins
    and Devanagari (R1 trade-off).

  Make T003 pass.

---

## Phase 4: User Story 2 — Charts appear (P1)

**Goal**: FR-003, FR-004 and FR-005. **Independent Test**: a payload with one bar, one
line and one donut chart produces a PDF with vector drawings in the chart section, and
no "No data" text.

- [X] T005 [US2] Tests in `report/tests/test_pdf_export_quality.py`:
  - charts with data → the PDF chart area contains vector drawings, and "No data for
    the selected period" is absent;
  - a chart with no series data → "No data for the selected period.";
  - a drawing that raises → "This chart could not be shown.", the error is logged and
    the response is still 200;
  - `renderPM` is never called (patch it to raise).

  Update `test_chart_render_failure_is_logged_not_silent` in
  `report/tests/test_report_execution.py` to the new return value.
- [X] T006 [US2] In `report/chart_render.py`, replace `render_chart_png` with
  `render_chart(chart) -> ChartImage`:
  - `ChartImage` is a dataclass with `status` (`ok`/`empty`/`failed`) and `data_uri`;
  - the same `_bar_drawing` / `_line_drawing` / `_pie_drawing` are used;
  - output goes through `reportlab.graphics.renderSVG.drawToString` as
    `data:image/svg+xml;base64,…`;
  - the logging on failure is kept;
  - the `renderPM` import is removed.
- [X] T007 [US2] In `report/export.py` `export_pdf`:
  - use `render_chart`; pass `status` and `data_uri` to the template;
  - drop the temporary PNG files for charts (keep the tmp-path cleanup for other
    assets).
- [X] T008 [US2] In `horilla_theme/templates/report/standard_report_pdf.html`, render the
  chart cell by status:
  - `ok`: `<img src="{{ chart.data_uri }}" …>` at the existing size;
  - `empty`: "No data for the selected period.";
  - `failed`: "This chart could not be shown."

  Make T005 pass.

---

## Phase 5: User Story 3 — Figures and layout (P2)

**Goal**: FR-006, FR-007 and FR-008. **Independent Test**: export Joiners & Leavers and
Attendance Summary as PDF and check three things:

- Net change reads `1`;
- the KPI table is inside the margins;
- the period appears once.

- [X] T009 [P] [US3] Tests in `report/tests/test_pdf_export_quality.py`:
  - KPI `{"label": "Net change", "value": 1}` → `1`, with no currency symbol, in the
    PDF KPI table, the highlight line and the Excel KPI cell;
  - `{"label": "Net pay", "value": 1000}` → money;
  - `unit="count"` wins over a money word;
  - the KPI table's drawn width is no more than the page width minus the margins, in
    portrait and landscape (via `fitz` drawings bbox);
  - with a preset whose label equals the date range, the range appears exactly once in
    the header text.
- [X] T010 [US3] Unit-aware formatting in `report/export.py`:
  - KPIs honour `kpi["unit"]` (`count`, `money`, `percent`, `hours`, `days`) in the
    PDF KPI text, the highlights and the Excel KPI cells;
  - `_looks_money_header` matches **whole words**, and returns False for labels with
    change, count, headcount, hc or employees.

  In `report/metrics/workforce.py`, Joiners & Leavers declares `unit: "count"` on its
  four KPIs. Check the other metric modules for count KPIs whose labels contain a
  money word, and declare `count` on them.
- [X] T011 [P] [US3] In the PDF template, give the KPI table explicit `<col>` widths:
  - without compare: 38 / 17 / 45 %;
  - with compare: 28 / 14 / 14 / 14 / 30 %.
- [X] T012 [P] [US3] In `report/export.py`, add the preset label to the period only
  when its normalised text differs from `_period_label(period)`. Make T009 pass.

---

## Phase 6: Polish

- [X] T013 Run the 18-report probe (quickstart §2) on the running stack, with payroll
  still switched off. Record the result in `specs/003-report-pdf-fixes/check.md`:
  - status, content type and timing for each report;
  - the Vietnamese name present in the PDF wherever it is in the Excel;
  - 0 chart errors in the log;
  - drawings present in the 12 chart-bearing PDFs.
- [X] T014 Run the gates (ruff, Black, isort) and the `report` suite, plus `base` and
  `employee` because the formatting helpers are shared. Do a startup check with the
  owner's `HORILLA_DISABLED_APPS`.
- [X] T015 Add a CHANGELOG `## [Unreleased]` → `### Fixed` entry: PDF reports now render
  Vietnamese names, show their charts, format counts as counts, fit the KPI table and
  show the period once. No dependency or image change; `collectstatic` picks up the
  font.
- [X] T016 Commit on `003-report-pdf-fixes` as
  `[FIX] REPORT: Make the Standard Report PDFs render names, charts and figures correctly`.
  Push and open the PR to `develops` only when the owner asks.

---

## Dependencies & Execution Order

- **T001 → T002** come first.
- **US1 (T003–T004)**, **US2 (T005–T008)** and **US3 (T009–T012)** are independent of
  each other after T002. They touch the same `export.py` and template, so run them in
  sequence: US1 → US2 → US3.
- Within a story, the tests come first.
- **Polish (T013–T016)** comes last.

### Parallel opportunities

- T009 can be written beside T005.
- T011 ∥ T012 (template vs `export.py` period).

## Implementation Strategy

1. **US1 + US2 (P1)** remove the two defects that make the PDFs unusable.
2. **US3** then removes the presentational ones.
3. The 18-report probe (T013) is the acceptance check against the 2026-12-02 findings.
