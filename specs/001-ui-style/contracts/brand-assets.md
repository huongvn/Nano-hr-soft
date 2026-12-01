# Contract: Brand assets

Templates, emails and PDF renderers reference these paths today. After the feature, each
path serves Canopi artwork. The paths and pixel sizes stay the same, so callers do not
change.

| Path (served under `STATIC_URL`) | Size | New content | Used by |
|---|---|---|---|
| `favicons/favicon.ico` | 16/32/48 multi | from `canopi-logo/favicon.ico` | every page `<link rel="icon">` |
| `favicons/favicon-16x16.png` | 16×16 | `canopi-logo/favicon-16x16.png` | 34 templates |
| `favicons/favicon-32x32.png` | 32×32 | `canopi-logo/favicon-32x32.png` | 34 templates |
| `favicons/apple-touch-icon.png` | 180×180 | `canopi-logo/apple-touch-icon.png` (replaces the existing Horilla icon; 31 templates link it) | iOS home screen |
| `favicons/android-chrome-192x192.png` | 192×192 | `canopi-logo/android-chrome-192x192.png` | web-app manifest |
| `favicons/android-chrome-512x512.png` | 512×512 | `canopi-logo/android-chrome-512x512.png` | web-app manifest |
| `favicons/favicon.svg` | vector | `canopi-logo/favicon.svg` (new) | modern browsers |
| `favicons/site.webmanifest` | — | new; `"name": "Canopi"`, `"short_name": "Canopi"`, `theme_color #4661dd`, `background_color #ffffff`, icons above | add-to-home-screen |
| `images/ui/auth-logo.png` | 200×54 | Canopi wordmark (mark + "Canopi") | auth pages, company fallback icon (`base/models.py:129`) |
| `images/ui/horilla-logo.png` | 1006×274 | Canopi wordmark, large | email headers (payroll, helpdesk, onboarding templates) |
| `images/ui/horilla-sticker-round.png` | 900×900 | Canopi mark centred on white, round-safe | email/PDF inline logo (`leave/threading.py`, `base/forms.py`, `onboarding/views.py`) |
| `horilla_theme/assets/img/logo.svg` | 75×58 viewBox | Canopi mark (vector) | sidebar / auth fallback in the theme templates |
| `horilla_theme/assets/img/horilla-logo.png` | 500×528 | Canopi mark | theme fallbacks |
| `images/ui/canopi-wordmark-dark.png` (new) | 200×54 | wordmark whose navy parts are drawn in `#e7eaf4` | logo on dark surfaces (dark theme sidebar/login panel) |
| `images/ui/canopi-wordmark-dark-lg.png` (new) | 1006×274 | dark-surface wordmark, large | header brand step in dark mode (`_crumb_brand.html`) |
| `horilla_theme/assets/img/canopi-mark-dark.png` (new) | 500×528 | mark with the navy ring drawn `#e7eaf4` | sidebar fallback icon in dark mode |

Rules:

- The wordmark is a logotype, not typed text: Inter 800 with tight tracking, and the "i" dot
  is a mint disc echoing the centre of the mark (owner feedback during US2).
- When white-labelling is off, the first breadcrumb step in the header shows the wordmark
  at the page-title height (40px). When it is on, the step shows the company name.

- The white-labelling override still wins: when a company has its own `icon`, that icon
  is shown, exactly as today.
- Every `<img>` showing these assets has `alt="Canopi"` (or the company name when
  white-labelled).
- The source files in `canopi-logo/` are the canonical artwork. Derived files are
  generated from them, not edited by hand.
