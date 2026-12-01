# Contract: External surfaces (what changes, what must not)

## Changes (user-visible)

| Surface | Before | After |
|---|---|---|
| `GET /api/swagger/`, `/api/redoc/` (`openapi.Info`) | title "Horilla API", terms `https://www.horilla.com/terms/`, contact `support@horilla.com` | title "Canopi API". `terms_of_service` and `contact` are removed |
| Page `<title>` fallback (`white_label_company_name`) | "Horilla" | "Canopi" (company name still wins when white-labelling is on) |
| Report subscription email subject | `[Horilla] <name>` | `[Canopi] <name>` |
| Async report export emails | "Horilla report ready / failed: …" | "Canopi report ready / failed: …" |
| Exported workbook metadata (creator, title, product line) | "Horilla HR", "Horilla Report", "Horilla HR · Standard Reports" | "Canopi", "Canopi Report", "Canopi · Standard Reports" |
| Activity feed actor for system actions | "Horilla Bot" | "Canopi Bot" |

## Must NOT change (machine contracts, FR-017)

| Surface | Value kept | Why |
|---|---|---|
| `GET /health/` JSON | `"product": "horilla"` | mobile and API clients identify the server by it (`horilla/urls.py:42-56`) |
| Response headers | `X-Horilla-Pivot-Truncated`, `X-Horilla-Pivot-Limit` | read by `report/static/report/js/pivot_safety.js`; internal protocol |
| API URL paths `/api/…`, `/api/v1/…` | unchanged | existing integrations |
| Stored username of the system user | `"Horilla Bot"` | looked up by 7 call sites; stored data keeps its names |
| Module, template and static file paths | unchanged | FR-017; avoids a migration and template churn |
| Env/setting names (`HORILLA_DISABLED_APPS`, `HORILLA_TRUSTED_PROXIES`, …) | unchanged | operator configuration |
