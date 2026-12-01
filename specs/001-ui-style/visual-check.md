# Visual check — US2 (T043)

**Date**: 2026-12-01.

**Setup**: headless Google Chrome driven by Playwright against the dev stack
(`docker compose`, 2 gunicorn workers). The nine optional modules from
`HORILLA_DISABLED_APPS` were switched off. The run used a temporary superuser
`fhui-visual`, deleted after the check.

**Checklist used**: ui-ux-pro-max pre-delivery items — light/dark contrast, focus
visibility, colour not the only signal, brand consistency.

## Screens checked

| Screen | Light | Dark | Notes |
|---|---|---|---|
| Login (`/login/`) | ✓ | n/a (card is always white) | Canopi mark, "Welcome to Canopi HR", page background primary-100 tint, Sign-in button `#4661dd` |
| Dashboard (`/dashboard/`) | ✓ | ✓ | Header brand step shows the Canopi wordmark at title height. Active nav, buttons and the "This Month" pill are primary-600. Dark: navy page `#01071d`, cards `#151d3b`, readable text |
| Setup checklist banner | ✓ | ✓ | Coral gradient and tints replaced (`#3d1510` and similar → primary 950/100…) |
| Guided tour popover | ✓ | — | Said "Welcome to Horilla 👋" (tour text is stored in the DB) → fixed by migration `horilla_tour/0089` |

## Issues found and fixed during the check

1. **The header brand was small grey text.** The first breadcrumb step was the plain
   word "Canopi". It now renders the wordmark (`_crumb_brand.html`, 40px tall, with a
   light/dark variant) unless white-labelling is on, in which case the company name
   stays as before.
2. **Wordmark looked like plain text.** It was rebuilt as a logotype: Inter 800, tight
   tracking, and the "i" dot is a mint disc echoing the mark (`tools/build_wordmark.py`).
3. **Seeded tour text said Horilla.** Data migration `horilla_tour/0089`, which only
   rewrites the exact seeded texts and is reversible. Covered by
   `test_seeded_guided_tours_say_canopi`.
4. **50 near-coral variants outside the original mapping.** Examples: `#e34e38`,
   `#fdeeeb`, `#cf432e` and email header tints. They were classified by hue (5.5–13.5°)
   and lightness and mapped to the blue step of the nearest lightness. They are now
   part of `LEGACY_TO_CANOPI`, so `test_no_legacy_coral` guards them.
   - Semantic reds deliberately kept: error/"clear filters" `#c0392b`/`#ff7a6b`, red
     button `#d71d00`, avatar palettes `#e74c3c`, and the jQuery UI `.ui-state-error`
     border `#f1a899`. That last one was briefly changed by the tool and then reverted.
5. **Chart series contrast.** In the first palette draft, `#54ab79` (2.81) and
   `#f59e0b` (2.15) were below 3:1 on white. They were replaced, and the series was
   extended to 10 colours with a separate dark series. Dashboards read
   `window.CANOPI_CHART` (light or dark chosen from the `dark` class).
6. **Dashboard dark greys.** `cardBg` `#242424` and the axis subtext `#64748b`/`#94a3b8`
   were below AA. They now use the navy scale and muted tokens (7.15:1 / 5.84:1).

## Not checked visually

- Pages of the nine disabled modules (payroll, recruitment, …). Their templates were
  remapped by the same tool and pass the legacy-colour scan, but nobody looked at them
  in a browser.
- Emails and PDF exports. Their colour tokens changed (`report/export.py`, mail
  templates). The text content is covered by tests, but the files were not opened.

## SC-001 sweep (T049)

**Method**: a rolled-back crawl as a throwaway superuser, with every module installed.
It took about 4,000 pages per run: every argument-free URL plus the links found on
them; destructive URLs skipped. It scans visible text, `<title>`, and the
`alt`/`title`/`placeholder`/`aria-label` attributes for "horilla" in any case.
Setting names `HORILLA_*` are excluded (FR-017).

| Run | Matching | Pages with hits | What was found → fix |
|---|---|---|---|
| 1 | `\bhorilla\b` | 36 | (a) Auto-generated "horilla mail template" permission labels → `Meta.verbose_name` plus migration `base/0023`, which renames the stored permission names. (b) Lower-case "horilla" in help text → reworded. (c) Default FAQs, mail templates and automations in `load_data/*.json` that the UI offers to load → rebranded, with sample e-mails moved to `@example.com`. |
| 2 | `horilla` anywhere | 6 | (d) Six apps' auto display names such as "Horilla_Audit" → explicit `verbose_name`. (e) The Audit & History model picker showed internal app labels → shows app display names. (f) The automation model picker showed class names ("HorillaUser") → shows the model's display name. (g) A dead `_("horilla-theme")` breadcrumb key and a report description → fixed. |
| 3 | `horilla` anywhere | 4 | Only `/admin/auditlog/logentry/<id>/change/` remains: raw stored audit payloads, accepted below. **SC-001 met.** 3,995 pages visited (3,796 × 2xx). |

**Accepted** under FR-017 ("stored data keeps its names"):

- `/admin/auditlog/logentry/<id>/change/`, Django's raw audit-log viewer, prints
  stored change payloads such as `horilla_views.ColumnOrder`. That is technical stored
  data in the developer admin, not product text.

All findings from runs 1–2 have guard tests: `TranslatableAndLabelTests`,
`ModelPickerLabelTests`, `test_seeded_guided_tours_say_canopi` and
`test_default_content_offered_to_users`.
