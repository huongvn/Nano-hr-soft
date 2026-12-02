# Live check: Standard Report PDFs (T013)

**Date**: 2026-12-02. **Stack**: `docker compose` on this machine. Payroll is switched
off (`apps.is_installed("payroll")` is False).

**Request**: `/report/standard/<slug>/export/?period_preset=this_month&employment_status=all`.
The PDF and the Excel were requested for each of the 18 reports, as superuser, through
the Django test client in the web container. Each PDF was read back with PyMuPDF.

## Result per report

| Report | PDF | Excel | PDF time | Charts in PDF | Note |
|---|---|---|---|---|---|
| diversity-snapshot | 200 | 200 | 0.87 s ¹ | drawn | |
| exit-analysis | 200 | 200 | 0.19 s | none defined | |
| headcount-bridge | 200 | 200 | 0.52 s | drawn | |
| joiners-leavers | 200 | 200 | 0.57 s | drawn | Vietnamese name exact; Net change "1" |
| new-hire-90-day-attrition | 200 | 200 | 0.37 s | drawn | |
| span-of-control | 200 | 200 | 0.33 s | "No data" | chart has 0 categories: correct |
| tenure-longevity | 200 | 200 | 0.39 s | drawn | |
| turnover-attrition | 200 | 200 | 0.59 s | drawn | |
| workforce-composition | 200 | 200 | 0.41 s | 1 drawn, 1 "No data" | "By Employee Type" is empty: correct |
| absenteeism-rate | 200 | 200 | 0.52 s | drawn | |
| attendance-summary | 200 | 200 | 0.54 s | drawn | KPI table fixed (see below) |
| leave-utilization | 200 | 200 | 0.36 s | "No data" | chart has 0 categories: correct |
| leave-liability | 200 | 200 | 0.36 s | "No data" | chart has 0 categories: correct |
| overtime-analysis | 200 | 200 | 0.38 s | "No data" | chart has 0 categories: correct |
| unscheduled-absence | 200 | 200 | 0.39 s | drawn | |
| audit-activity | 200 | 200 | 0.43 s | drawn | |
| visa-contract-expiry | 200 | 200 | 0.21 s | none defined | pre-existing payroll error, see below |
| document-expiry-aging | 200 | 200 | 0.18 s | none defined | |

¹ First request after the gunicorn reload. On the re-run after the last fix, the
slowest of the 18 PDFs took 0.79 s.

## Against the success criteria

| Criterion | Result |
|---|---|
| SC-001 names | The only report in this data set that lists the Vietnamese name is joiners-leavers. Its PDF contains "Nguyễn Văn Hưởng Test" exactly. All 18 PDFs embed only DejaVuSans and DejaVuSans-Bold. |
| SC-002 charts | Every chart with data is drawn as vectors. Each of the 5 "No data" areas belongs to a chart whose payload has no categories. 0 "could not be shown" messages. 0 chart errors in the log (it had 24 on 2026-12-02). |
| SC-003 units | "Net change" reads "1", with no "$". |
| SC-004 margins | No word on any page of the 18 PDFs ends within 20 pt of the right edge. In each KPI table, Notes starts well right of Value. |
| SC-005 period | Every header reads "Reporting period: 2026-12-01 → 2026-12-02", once. |
| SC-006 time | All 36 exports return 200. The slowest PDF took 0.87 s, under 1 s. |

## Found during the check, and fixed

- **The KPI Notes column was still squeezed** in Attendance Summary, one word per line
  beside the table. The column widths were not the cause: xhtml2pdf collapses a
  column that holds an empty cell, and "Active headcount" has no note (research R4).
  - **Fix**: an empty KPI note or data cell renders as `&nbsp;`.
  - **Tests**: `test_kpi_table_stays_inside_the_page` (strengthened) and
    `test_an_empty_data_cell_keeps_its_column` (new).
  - **Re-check**: Notes now spans 45% of the width, and "Sum of overtime" reads on one
    line.
- **svglib warned "Can't handle color: None"** on every line chart. renderSVG writes
  `fill: None`, which `render_chart` now writes as `fill: none`. The tests produce 0
  warnings.

## Not in scope, noted

- **visa-contract-expiry logs 2 errors with payroll off.** In
  `report/metrics/compliance.py`, the report imports `payroll.models.models.Contract`.
  The report then shows its "source unavailable" state, and the export still returns
  200. The errors are not about charts or fonts. They are a Principle I matter and
  existed before this feature.
- **Chart labels are small.** Charts are drawn at 560 × 260 pt and shown at 84 mm, so
  their 7 pt axis labels print at about 3 pt. They are readable when zoomed in, but
  barely readable on paper.
