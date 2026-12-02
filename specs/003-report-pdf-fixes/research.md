# Research: Correct Standard Report PDFs

**Sources**:

- probes run in the web container on 2026-12-02;
- `report/export.py`, `report/chart_render.py`, `report/metrics/workforce.py`;
- `horilla_theme/templates/report/standard_report_pdf.html`;
- the test exports of all 18 reports.

## R1. PDF font (FR-001, FR-002)

**Found**:

- The PDF template loads `payroll/fonts/Poppins_Regular.ttf` through `@font-face` and
  `_pdf_link_callback`. With payroll switched off, the static finder cannot resolve it,
  and xhtml2pdf falls back to Helvetica. Helvetica is a base-14 face with no Vietnamese,
  so "Nguyễn Văn Hưởng" became "NguyIn VIn HIIng".
- **Poppins itself lacks 88 of the 134 Vietnamese letters checked**. Even with payroll
  installed, most names would still break. Moving the file is not enough; the face
  must change.
- **DejaVu Sans and DejaVu Sans Bold cover all 134.** Both are in the image
  (`/usr/share/fonts/truetype/dejavu/`, 741 KB + 692 KB). The licence is Bitstream
  Vera plus public-domain changes, which is free to redistribute and compatible with
  LGPL. DejaVu Sans Mono misses 46, so it is not used.
- The brand face, Inter, is only referenced from the Google Fonts CDN. No TTF is in the
  repository, and no woff2→ttf tool is in the image.

**Decision**: bundle **DejaVu Sans (regular and bold)** in `report/static/report/fonts/`
with its licence file. Register it in the template as the body face, with a bold
variant, and keep Helvetica only as the last fallback. Point `PDF_FONT_STATIC_PATH` at
the new file.

**Trade-off: Devanagari.** Poppins also carries Devanagari, which DejaVu Sans does not.
The existing `PdfFontEmbeddingTests` only asserts that a TrueType face is embedded, and
mentions Devanagari in a comment. This install's names are Vietnamese and Latin, so the
coverage that matters is Vietnamese. A Devanagari name would show missing-glyph marks,
never look-alike letters (spec, Edge Cases). If an install needs another script, add a
face for it through the same registration.

**Rejected**:

- Moving Poppins: it still lacks Vietnamese.
- Inter: it needs a download and a conversion step that are not available offline. It
  can replace DejaVu later as a brand refinement, through the same two lines.
- Reading the system font path at runtime: it breaks outside the Docker image, which
  contradicts FR-002 (the font ships with the module).

## R2. PDF charts (FR-003, FR-004, FR-005)

**Found**:

- `chart_render.render_chart_png` builds a reportlab `Drawing`, then calls
  `renderPM.drawToFile(..., fmt="PNG")`. Reportlab 4.0.9 needs the `rlPyCairo` (or
  legacy `_rl_renderPM`) backend for that, and neither is installed. Every chart raised
  `RenderPMError`, 24 times across the 18 reports. The function returned `None`, and
  the template showed "No data for the selected period." That is the misleading
  message (FR-004).
- `svglib` 1.5.1 is already installed, because xhtml2pdf 0.2.17 requires it.
  `reportlab.graphics.renderSVG` is pure Python.
- **Probe**: a `VerticalBarChart` drawing, rendered with `renderSVG.drawToString` and
  embedded as `<img src="data:image/svg+xml;base64,...">` in an xhtml2pdf document,
  gave a PDF with **15 vector drawings and no error**.

**Decision**: render each chart to **SVG** (`renderSVG`) and embed it as a data URI.
xhtml2pdf then draws it as vectors through svglib.

- No new dependency and no image rebuild (FR-005).
- The output is sharper than a PNG at any zoom.
- The chart functions keep building the same `Drawing`; only the last step changes.

**Distinguish "no data" from "failed"**: the chart helper returns a small result,
`ok` / `empty` / `failed`. The template shows:

- the chart when `ok`;
- "No data for the selected period." when `empty`;
- "This chart could not be shown." when `failed`, with the exception logged as today.

**Rejected**:

- Adding `rlPyCairo`: it needs Cairo system libraries and a heavy rebuild (FR-005).
- Re-drawing the charts with Pillow: a second chart implementation to maintain.
- Embedding a reportlab `Drawing` flowable directly: the PDF is produced from HTML by
  xhtml2pdf, which has no hook for native flowables in a table cell.

## R3. Units (FR-006)

**Found**:

- `_looks_money_header()` treats any label **containing** `net`, `pay`, `cost` and so
  on as money. "Net change" (a headcount) is matched by `net`, so it printed `$1.00`,
  in both the KPI table and the highlight line.
- The same substring test would also catch labels such as "Payroll employees" or
  "Network team".

**Decision**:

1. KPIs may declare `"unit": "count" | "money" | "percent" | "hours" | "days"`. A
   declared unit always wins.
2. Without one, the heuristic matches **whole words** only. It never treats a label
   that contains `change`, `count`, `headcount`, `hc` or `employees` as money.
3. Joiners & Leavers declares `unit: "count"` for Joiners, Leavers, Net change and
   Closing HC.

The same formatter feeds the PDF highlights, the KPI table and the Excel KPI cells, so
all three agree.

## R4. Key-metrics table width (FR-007)

**Found**: `.kpi-table` uses `table-layout: fixed` with no column widths. xhtml2pdf then
sized the columns from the header text, so in portrait the Value column took most of the
width and Notes was pushed past the margin, wrapping one letter per line.

**Decision**: give the KPI table explicit `<col>` widths that add up to 100%:

- without compare: Metric 38%, Value 17%, Notes 45%;
- with compare: Metric 28%, Value 14%, Prior 14%, Change 14%, Notes 30%.

The data table keeps its current behaviour (landscape and dense modes).

**Found in T013 (the live probe)**: the widths alone did not fix Attendance Summary.

- Its first KPI, "Active headcount", has no note. **xhtml2pdf collapses a column that
  holds an empty cell.** Notes shrank to a strip beside the table, one word per line.
- A minimal table shows it: the same widths work with `&nbsp;` in the cell and fail
  with an empty cell.
- The data table has the same risk wherever a value is blank.

**Added decision**: an empty KPI note or data cell is rendered as `&nbsp;`. A zero
stays a zero. Tests now check that a note reads on one line, with an empty note in
the KPI table and an empty cell in the data table.

## R5. Reporting period shown twice (FR-008)

**Found**: for a preset such as "This month", `period["label"]` is itself the date
range. The export prefixes it to `_period_label()`, which also renders the dates, so
the header read "2026-12-01 → 2026-12-02 · 2026-12-01 → 2026-12-02".

**Decision**: prefix the declared label only when its text differs from the date range
(compared after normalising whitespace and arrows). Otherwise show the range once.

## R6. Testing approach

- `report/tests/test_pdf_export_quality.py`. It generates real PDFs through the export
  function and reads them back with PyMuPDF (`fitz`, already a dependency):
  - a Vietnamese name round-trips exactly, **with payroll's static finder unavailable**;
  - the PDF uses the bundled face;
  - a chart-bearing report contains vector drawings and no "No data" text when there
    is data;
  - a forced render failure shows the "could not be shown" text;
  - "Net change" has no currency symbol in the PDF and Excel;
  - the KPI table fits the page width;
  - the period appears once.
- Re-run the 18-report probe from the 2026-12-02 test (all formats return 200, timing
  under 1 s).
