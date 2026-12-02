# Contract: Standard Report PDF output

Applies to all 18 Standard Reports exported with `format=pdf`. Each line is checked by
`report/tests/test_pdf_export_quality.py` or by the 18-report probe (quickstart).

## Text

- Employee names and other stored text are extracted from the PDF exactly as stored.
  For example "Nguyễn Văn Hưởng" stays "Nguyễn Văn Hưởng".
- The body face is the bundled DejaVu Sans, and headings use DejaVu Sans Bold.
  Helvetica appears only when no text needs it.
- This holds whether or not the payroll app (or any other optional app) is installed.

## Charts

Each chart declared by a report renders in one of three ways:

| State | Shown in the PDF |
|---|---|
| `ok` | The chart as vector graphics, with its title |
| `empty` (no categories or series data) | "No data for the selected period." |
| `failed` (any exception while drawing) | "This chart could not be shown." The error is logged; the export still returns 200 |

## Figures

| Unit | Format |
|---|---|
| `count` | Whole number with a thousands separator, with no currency symbol and no decimals (for example `1`, `-2`, `1,250`) |
| `money` | The install's currency symbol and position, two decimals |
| `percent` | One decimal and `%` |

When a KPI declares no `unit`, a label is treated as money only when a whole word in it
is a money word (gross, net pay, salary, wage, allowance, deduction, amount, cost, pay).
It is never treated as money when it names a count (change, count, headcount, hc,
employees).

## Layout

- The KPI table spans the page width with fixed column shares and never goes past the
  margins in portrait or landscape.
- The header states the reporting period once. A preset name is prefixed only when it
  differs from the date range.
