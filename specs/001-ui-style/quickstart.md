# Quickstart: validate the Canopi rebrand

## Prerequisites

- Branch `001-ui-style` checked out. The dev stack is running (`docker compose up -d`)
  and the web container is named `nano-hr-soft-web-1`.
- Apply the theme migration:

  ```bash
  docker exec -w /app nano-hr-soft-web-1 python manage.py migrate horilla_theme
  ```

## 1. Automated checks (all modules installed)

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \
  python manage.py test horilla_theme report horilla_audit base --noinput
```

Expected:

- `test_brand_guard`: no "Horilla" in shipped user-facing strings or rendered key pages.
- `test_canopi_palette`: every role pair meets its contrast threshold; "Canopi" is the
  single default theme.
- The migration test passes forward and backward.
- Existing tests still pass.

Formatting gates (same versions as CI):

```bash
uvx ruff@0.16.5 check .
uvx --from black==24.4.2 black --check <changed .py files>
uvx --from isort==5.13.2 isort --check-only --profile black <changed .py files>
```

## 2. Translations compile

```bash
docker exec -w /app nano-hr-soft-web-1 python manage.py compilemessages
grep -c 'Horilla' horilla/locale/*/LC_MESSAGES/django.po   # expected: 0 in msgid/msgstr lines
```

## 3. Visual check (light and dark)

1. Open http://localhost:8000 signed out. The tab shows the Canopi icon and title, the
   login page shows the Canopi wordmark, and nothing says Horilla.
2. Sign in, then visit the dashboard, employee list, employee profile, attendance,
   leave, settings, a modal form and a delete confirmation.
   - Primary buttons are blue `#4661dd`; focus rings and active menu items are logo blue.
   - Approved badges are mint with navy text.
3. Toggle dark mode. The background becomes navy (not black), text is readable, and the
   sidebar logo uses the light-ring variant.
4. Open `/api/swagger/`. The title is "Canopi API" and there are no horilla.com links.
5. Hover any info icon. The tooltip text shows and no link opens.

## 4. Full sweep (SC-001)

Run the rolled-back admin crawl (the same approach used for the optional-modules
feature) with all modules installed. Grep the collected visible text and `<title>`s for
`(?i)horilla`.

Expected: 0 hits, excluding URLs, page-source attributes and the machine contracts
listed in `contracts/external-surfaces.md`.

## 5. Theme picker still works

In Settings → Color theme, switch a company to "Ocean Blue Theme" and back to "Canopi".
The interface follows the choice. The login page uses the default theme (Canopi).
