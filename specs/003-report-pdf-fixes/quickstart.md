# Quickstart: validate the Standard Report PDF fixes

## 1. Automated

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \
  python manage.py test report --keepdb --noinput
```

`test_pdf_export_quality` covers:

- the Vietnamese name with payroll's static files unavailable;
- the bundled font;
- vector charts and no false "no data";
- the "could not be shown" message;
- the Net change unit in PDF and Excel;
- the KPI column widths;
- the period shown once.

Then run the formatting gates: ruff, Black and isort.

## 2. The 18-report probe (as in the 2026-12-02 test)

For every report slug, export PDF and Excel with `period_preset=this_month`. Expect:

- every response is HTTP 200, with a PDF or XLSX content type, in under 1 s;
- the PDF text contains "Nguyễn Văn Hưởng Test" wherever the Excel does;
- no `RenderPMError` (or any other chart error) in the log;
- the 12 chart-bearing reports contain vector drawings in their chart section;
- no PDF reads "No data for the selected period" where the Excel chart has data.

## 3. By eye

Open three exports and check them:

| Export | Check |
|---|---|
| Joiners & Leavers PDF | The name renders correctly, Net change reads `1`, and the period appears once |
| Attendance Summary PDF | The "Attendance Records by Department" chart is drawn, and the Key metrics table fits the page |
| Any PDF, with payroll still switched off | Identical output |
