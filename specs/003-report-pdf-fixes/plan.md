# Implementation Plan: Correct Standard Report PDFs

**Branch**: `003-report-pdf-fixes` | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-report-pdf-fixes/spec.md`

## Summary

Five defects in the Standard Report PDFs, each with a root cause found in testing
(research R1–R5):

| # | Defect | Fix |
|---|---|---|
| 1 | Garbled Vietnamese names | Bundle **DejaVu Sans (regular and bold)** in the report app. The current Poppins face is hosted by payroll and lacks Vietnamese anyway. |
| 2 | Missing charts | Render each chart to **SVG** (pure-Python `renderSVG`) instead of PNG (`renderPM`, whose backend is not installed). xhtml2pdf draws the SVG as vectors through svglib, which is already installed. |
| 2 | A render failure reads as "no data" | The chart helper reports `ok` / `empty` / `failed`, and each gets its own message. |
| 3 | "Net change: $1.00" | KPIs may declare a `unit`. Without one, the money heuristic matches whole words only and never treats counts as money. |
| 4 | KPI table overflows | Explicit `<col>` widths for the KPI table. |
| 5 | Period shown twice | Prefix the preset label only when it differs from the date range. |

There is no schema change, no new dependency and no image rebuild.

## Technical Context

**Language/Version**: Python 3.12, Django 5.2

**Primary Dependencies** (all already installed): xhtml2pdf 0.2.17, reportlab 4.0.9
(`renderSVG`), svglib 1.5.1, openpyxl, PyMuPDF (tests).

**Storage**: none. Only static assets change: two TTF files and a licence file.

**Testing**: Django `TestCase` in `report/tests/`. Each test produces a real PDF and
reads it back with PyMuPDF.

**Target Platform**: Linux container (web), and any install without payroll.

**Project Type**: Django monolith, `report` app plus its template in `horilla_theme`.

**Performance Goals**: each of the 18 reports keeps exporting in under 1 s on the test
install (SC-006). SVG charts are cheaper than PNG rasterising.

**Constraints**:

- no optional-module dependency (FR-002, Principle I);
- no new system component or image rebuild (FR-005);
- Excel and the Explorer keep their output (FR-009).

**Scale/Scope**:

- 3 Python modules: `report/export.py`, `report/chart_render.py`,
  `report/metrics/workforce.py`;
- 1 template;
- 2 font files.

## Constitution Check

*GATE: must pass before Phase 0 research; re-checked after Phase 1 design.*

Constitution v1.1.0.

| Principle | How this feature complies | Status |
|---|---|---|
| I. Optional Modules Stay Optional | Removes the report app's hidden dependency on payroll's static font. The new font ships in `report/static/`. Tests run the PDF path with payroll's static files unavailable. | PASS (fixes a violation) |
| II. Tested Change | Each of the five defects gets a test in `report/tests/test_pdf_export_quality.py`, written first. The full `report` suite and the 18-report probe are re-run. | PASS |
| III. Scoped and Secure by Default | No view or permission change. Chart SVG is generated from numbers and escaped labels: `renderSVG` escapes text, and the data URI is base64. | PASS |
| IV. Data and Upgrade Safety | No migration. Upgrade needs only `collectstatic`, which the entrypoint already runs. | PASS |
| V. Conventions and Quality Gates | Extends the existing export and chart helpers; no new abstraction. Font licence file included. ruff, Black, isort. Commit `[FIX] REPORT:`. | PASS |
| Constraint: licensing | DejaVu fonts use the Bitstream Vera licence plus public-domain changes: redistributable and LGPL-compatible. The licence file ships beside them. | PASS |
| Workflow | Branch `003-report-pdf-fixes` from `develops`; PR to `develops` only. | PASS |

**Post-design re-check**: PASS. Nothing in the design adds a dependency or a migration,
or touches another module.

## Project Structure

### Documentation (this feature)

```text
specs/003-report-pdf-fixes/
├── spec.md
├── plan.md                 # this file
├── research.md             # R1–R6
├── contracts/pdf-output.md # what a correct PDF contains (tested)
├── quickstart.md
├── checklists/requirements.md
└── tasks.md                # next: /speckit-tasks
```

There is no `data-model.md`: the feature has no entities or schema.

### Source code (repository root)

```text
report/
├── static/report/fonts/
│   ├── DejaVuSans.ttf             # new (from the image's fonts-dejavu-core)
│   ├── DejaVuSans-Bold.ttf        # new
│   └── LICENSE-DejaVu.txt         # new
├── chart_render.py                # render_chart → ChartImage(status, svg_data_uri); SVG via renderSVG
├── export.py                      # PDF_FONT paths; chart status handling; unit-aware formatting;
│                                  # period label de-duplication
├── metrics/workforce.py           # Joiners & Leavers KPIs declare unit="count"
└── tests/test_pdf_export_quality.py  # new
horilla_theme/templates/report/standard_report_pdf.html
                                   # @font-face DejaVu (regular and bold); KPI <col> widths;
                                   # chart ok/empty/failed messages
```

**Structure Decision**: the fixes stay inside the `report` app and its existing PDF
template. The font moves from payroll's static files to the report app's own.

## Complexity Tracking

No constitution violations to justify.
