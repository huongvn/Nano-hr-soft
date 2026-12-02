# Feature Specification: Correct Standard Report PDFs

**Feature Branch**: `003-report-pdf-fixes`

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "Fix the PDF exports of the Standard Reports (Reports →
Standard Reports, 18 reports), found by testing on 2026-12-02. Excel exports and the
Explorer are correct; only the PDFs are wrong.

1. Vietnamese and other non-Latin names render as broken characters, because the PDF
   font comes from the payroll module, which is switched off on this install.
2. Charts are missing from 12 of 18 PDFs, and the chart area says 'No data for the
   selected period' although there is data.
3. Joiners & Leavers shows 'Net change: $1.00': a headcount formatted as currency.
4. The Attendance Summary PDF in portrait: the Key metrics table overflows the right
   margin.
5. The header repeats the reporting period."

## Context

The Standard Reports page offers 18 reports, each exported to PDF or Excel. A test on
2026-12-02 against the live install exported all 18 in both formats:

- Every export succeeded.
- **The Excel files and the Explorer pages were correct**: right figures, charts, and
  Vietnamese names with every diacritic.
- **The PDFs were wrong in five ways** (below).

The PDF is the format managers print and send on, so these defects reach the people
reading the reports.

The install has optional modules switched off, payroll among them. The report module
must work the same with or without them (constitution Principle I).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Names read correctly in PDF reports (Priority: P1)

An HR user exports a report listing employees, such as Joiners & Leavers, as a PDF and
sends it to a manager. Every employee name appears exactly as recorded, including
Vietnamese diacritics such as "Nguyễn Văn Hưởng", whatever optional modules are
switched off.

**Why this priority**: a report with garbled names is unusable for its purpose and
embarrassing to send. Most names in a Vietnamese company carry diacritics, so almost
every row is affected.

**Independent Test**: with payroll switched off, export Joiners & Leavers as PDF for a
period that includes an employee named "Nguyễn Văn Hưởng". The PDF text contains that
exact name.

**Acceptance Scenarios**:

1. **Given** an employee named "Nguyễn Văn Hưởng" in the report period, **When** any
   report that lists names is exported as PDF, **Then** the name appears exactly, with
   every diacritic.
2. **Given** the payroll module is switched off, **When** a PDF is exported, **Then**
   names still render correctly, and nothing depends on the payroll module.
3. **Given** names in other scripts (for example Chinese or Arabic) are stored,
   **When** a PDF is exported, **Then** they render if the bundled font covers them.
   They are never silently replaced by look-alike Latin characters.

---

### User Story 2 - Charts appear in PDF reports (Priority: P1)

A manager opens a PDF report that is meant to show charts (12 of the 18 reports do).
The charts are there, showing the same data as the tables and the Excel file. When a
period really has no data, the chart area says so. When a chart cannot be drawn for
another reason, the PDF never claims there is no data.

**Why this priority**: the charts are the summary a manager reads first. A chart area
saying "No data for the selected period" next to a table full of data is misleading.

**Independent Test**: export Attendance Summary as PDF for a period with attendance.
The PDF contains the "Attendance Records by Department" chart, and its values match the
Excel export.

**Acceptance Scenarios**:

1. **Given** a period with data, **When** any of the 12 chart-bearing reports is
   exported as PDF, **Then** each of its charts is present and drawn from the same
   figures as the Excel export.
2. **Given** a period with no data for a chart, **When** the PDF is exported, **Then**
   that chart area says "No data for the selected period".
3. **Given** a chart that cannot be drawn for any other reason, **When** the PDF is
   exported, **Then** the export still succeeds. The chart area says the chart could
   not be shown, not that there is no data, and the failure is logged.
4. **Given** the current install, **When** charts are produced, **Then** no new system
   component or rebuilt application image is needed.

---

### User Story 3 - Figures and layout read cleanly (Priority: P2)

A reader of any PDF report sees:

- each figure in its proper unit (a headcount as a count, money as money);
- tables that fit the page;
- a header that states the reporting period once.

**Why this priority**: these defects do not hide information, but they undermine trust
in the report ("$1.00" for one person) and look unprofessional.

**Independent Test**: export Joiners & Leavers and Attendance Summary as PDF and check
three things:

- the net change reads as a count;
- the Key metrics table stays within the margins, with a readable Notes column;
- the header shows the period once.

**Acceptance Scenarios**:

1. **Given** Joiners & Leavers with one joiner and no leavers, **When** exported as
   PDF, **Then** the net change reads "1" (with a sign where the report uses one),
   with no currency symbol or decimals. The PDF highlight line and the Excel file show
   the same value.
2. **Given** any report whose Key metrics table is printed in portrait, **When**
   exported as PDF, **Then** every column, including Notes, fits inside the page
   margins and the notes wrap as words, not as single letters.
3. **Given** any report, **When** exported as PDF, **Then** the header shows the
   reporting period exactly once.

---

### Edge Cases

- **Mixed scripts.** A name mixing Latin with diacritics and another script renders
  every character the bundled font covers. Characters it does not cover are shown as a
  visible missing-glyph mark, never as a different Latin letter.
- **Long tables.** A report longer than the PDF row limit keeps its existing "first 500
  rows" notice. The font and chart fixes do not change the row limit.
- **Empty charts.** A report with several charts, some with data and some without,
  shows the charts that have data and the "no data" message for the others.
- **All modules installed.** With every optional module switched on, the PDFs look and
  read the same as with them off.
- **Landscape reports.** Reports with many columns stay landscape. The layout fix must
  not push wide tables off the page.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Every PDF report MUST render employee names and other stored text with
  their exact characters, including Vietnamese diacritics.
- **FR-002**: The PDF typeface MUST ship with the report module or the shared theme,
  never with an optional module. PDFs MUST read the same whether optional modules are
  on or off.
- **FR-003**: Every PDF chart that has data MUST appear in the PDF, drawn from the same
  figures as the report's tables and Excel export.
- **FR-004**: A chart area MUST say "No data for the selected period" only when the
  chart has no data. A chart that cannot be drawn for another reason MUST be shown as
  unavailable, not as empty, and the failure MUST be logged. The rest of the export
  MUST still be produced.
- **FR-005**: Producing PDF charts MUST NOT need a new system component or a rebuilt
  application image.
- **FR-006**: Every figure MUST be shown in its unit: counts as whole numbers without a
  currency symbol, money as money, hours as hours, percentages as percentages. This
  holds in the PDF highlights, the key-metrics table and the Excel export alike. In
  particular, Joiners & Leavers "Net change" MUST read as a count.
- **FR-007**: Every PDF table MUST fit inside the page margins in its chosen
  orientation. Text columns such as Notes MUST wrap as words.
- **FR-008**: The PDF header MUST state the reporting period exactly once.
- **FR-009**: The Excel exports and the Explorer, which are correct today, MUST keep
  their current content.

### Key Entities

- **Standard report PDF**: the printable export of one of the 18 standard reports.
  It has a header (company, report title, reporting period), a details strip,
  highlights, applied filters, key metrics, charts and the data table.
- **Report chart**: one chart in a report, with its title and series. It is shown
  drawn, as "no data", or as "could not be shown".

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In all 18 PDF reports, 100% of employee names in a test data set with
  Vietnamese diacritics read exactly as stored, with optional modules both on and off.
- **SC-002**: In the 12 chart-bearing reports, 100% of charts with data appear in the
  PDF, and 0 chart areas say "no data" when the matching Excel chart has data.
- **SC-003**: Across all 18 PDF reports, 0 figures carry a unit that does not match
  their meaning.
- **SC-004**: Across all 18 PDF reports in their chosen orientation, 0 tables extend
  past the page margins.
- **SC-005**: Every PDF header states the reporting period exactly once.
- **SC-006**: All 18 reports still export in both formats without error, in about the
  same time as today (under 1 second each on the test install).

## Assumptions

- **Font.** A typeface that covers Latin with Vietnamese diacritics is enough for this
  install. It should match the Canopi brand where possible. Wider script coverage is
  welcome but not required.
- **Defect 2 scope.** The 12 chart-bearing reports and their chart definitions are
  unchanged. Only how the PDF draws them changes.
- **Excel exports.** Excel already renders names, charts and units correctly. It
  changes only if a unit fix (FR-006) shares its formatting.
- **Other modules.** Payroll's own documents (payslips), which also use the payroll
  font, are out of scope.
- **Test data.** The current install (company ABC, the employees "admin admin" and
  "Nguyễn Văn Hưởng Test", and 2 December 2026 attendance) is enough for the
  checks above, alongside automated tests.
