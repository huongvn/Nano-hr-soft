"""
The product presents itself as Canopi: no user-visible "Horilla" (spec 001-ui-style,
FR-001…FR-009, SC-001).

Internal names keep "Horilla" on purpose (FR-017, contracts/external-surfaces.md):
module and file paths, the stored username of the system bot, the X-Horilla-* headers,
"product": "horilla" in /health/, settings names, and code comments. The scanners
below skip exactly those.
"""

import ast
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

ROOT = Path(settings.BASE_DIR)
WORD = re.compile(r"\bHorilla\b")
SKIP_DIRS = {
    ".git",
    "node_modules",
    "migrations",
    "tests",
    "staticfiles",
    "specs",
    "canopi-logo",
    "vendor",
    "media",
    "__pycache__",
}

# Python files whose "Horilla" literals are machine-facing or match legacy data.
PY_FILE_ALLOWLIST = {
    # Demo-data scrubber: the literals are what it searches for in old fixtures.
    "base/demo_data/catalog.py",
    "base/demo_data/sanitize.py",
    # Startup error printed to the operator's console, not to end users.
    "horilla/settings/security.py",
}


def _iter_files(suffixes, roots=None):
    for base in roots or [ROOT]:
        for path in base.rglob("*"):
            rel = path.relative_to(ROOT)
            if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts):
                continue
            if path.is_file() and path.suffix in suffixes:
                yield path, rel.as_posix()


def _docstring_ids(tree):
    ids = set()
    for node in ast.walk(tree):
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            body = getattr(node, "body", [])
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
            ):
                ids.add(id(body[0].value))
    return ids


def python_hits():
    """Non-docstring string literals naming Horilla, minus machine-facing uses."""
    hits = []
    for path, rel in _iter_files({".py"}):
        if rel in PY_FILE_ALLOWLIST or path.name.startswith("test"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        skip = _docstring_ids(tree)
        for node in ast.walk(tree):
            # BOT_USERNAME = "Horilla Bot": the stored name, kept on purpose (FR-017).
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id.endswith("USERNAME")
                for t in node.targets
            ):
                skip.add(id(node.value))
            # username="Horilla Bot" lookups/creation; field__icontains="Horilla".
            if isinstance(node, ast.keyword) and (
                node.arg == "username"
                or (node.arg or "").endswith(("__icontains", "__contains"))
            ):
                skip.add(id(node.value))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in skip
                and WORD.search(node.value)
                and not node.value.startswith("X-Horilla-")
            ):
                hits.append(f"{rel}:{node.lineno}: {node.value[:80]!r}")
    return hits


_TEMPLATE_STRIP = [
    re.compile(r"{%\s*comment\s*%}.*?{%\s*endcomment\s*%}", re.S),
    re.compile(r"{#.*?#}", re.S),
    re.compile(r"<!--.*?-->", re.S),
    re.compile(r"/\*.*?\*/", re.S),  # CSS/JS block comments
    re.compile(r"(?m)^\s*//.*$"),  # JS line comments on their own line
    re.compile(r"(?<=[;{}),])\s*//[^\n'\"]*$", re.M),  # trailing JS comments
    re.compile(r"{%\s*(url|static|include|extends|load)\b[^%]*%}"),
    re.compile(r"{{[^}]*}}"),  # variables (internal names live here)
    re.compile(r'\b(href|src|action|class|id|name|for|hx-[\w-]+|data-[\w-]+)="[^"]*"'),
    re.compile(r"\b(href|src|action|class|id|name|for|hx-[\w-]+|data-[\w-]+)='[^']*'"),
]


_DEFAULT_FILTER = re.compile(r"""\|default:\s*(["'])[^"']*\bHorilla\b[^"']*\1""")


def template_hits():
    hits = []
    for path, rel in _iter_files({".html"}):
        if "/templates/" not in f"/{rel}" and not rel.startswith("static/auth/"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        # A template-variable fallback is shown when the variable is empty.
        for match in _DEFAULT_FILTER.finditer(text):
            lineno = text.count("\n", 0, match.start()) + 1
            hits.append(f"{rel}:{lineno}: {match.group(0)[:80]}")
        for pattern in _TEMPLATE_STRIP:
            text = pattern.sub(lambda m: "\n" * m.group(0).count("\n"), text)
        for lineno, line in enumerate(text.splitlines(), 1):
            if WORD.search(line):
                hits.append(f"{rel}:{lineno}: {line.strip()[:80]}")
    return hits


_JS_GETTEXT = re.compile(r"""gettext\(\s*(['"])(.*?)\1\s*\)""")


def js_hits():
    hits = []
    roots = [ROOT / "static" / "build" / "js", ROOT / "static" / "index"]
    for path, rel in _iter_files({".js"}, roots=[r for r in roots if r.exists()]):
        for lineno, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            for match in _JS_GETTEXT.finditer(line):
                if WORD.search(match.group(2)):
                    hits.append(f"{rel}:{lineno}: {match.group(2)[:80]}")
    return hits


class StaticBrandScanTests(SimpleTestCase):
    """Source text a user can see or receive must say Canopi."""

    def assertNoHits(self, hits):
        self.assertEqual(hits, [], "User-visible 'Horilla' found:\n" + "\n".join(hits))

    def test_python_strings(self):
        self.assertNoHits(python_hits())

    def test_templates(self):
        self.assertNoHits(template_hits())

    def test_javascript_gettext(self):
        self.assertNoHits(js_hits())

    def test_api_docs_title(self):
        from horilla_api.urls import API_INFO

        self.assertEqual(API_INFO.title, "Canopi API")
        self.assertFalse(getattr(API_INFO, "terms_of_service", None))
        self.assertFalse(getattr(API_INFO, "contact", None))
        self.assertNotRegex(API_INFO.description or "", WORD)

    def test_machine_contracts_unchanged(self):
        """FR-017: these must keep their internal names."""
        urls = (ROOT / "horilla" / "urls.py").read_text()
        self.assertIn('"product": "horilla"', urls)
        limits = (ROOT / "report" / "pivot_limits.py").read_text()
        self.assertIn("X-Horilla-Pivot-Truncated", limits)
        scheduler = (ROOT / "base" / "scheduler.py").read_text()
        self.assertIn('filter(username="Horilla Bot")', scheduler)


_NOT_SHOWN = re.compile(
    r"<script\b.*?</script>|<style\b.*?</style>|<!--.*?-->", re.S | re.I
)
_SHOWN_ATTR = re.compile(
    r"""\b(?:alt|title|placeholder|aria-label)\s*=\s*(["'])(.*?)\1""", re.S | re.I
)
_TAG = re.compile(r"<[^>]+>")


def visible(html: str) -> str:
    """What a person can read: text nodes plus alt/title/placeholder/aria-label."""
    html = _NOT_SHOWN.sub(" ", html)
    shown = [m.group(2) for m in _SHOWN_ATTR.finditer(html)]
    return _TAG.sub(" ", html) + "\n" + "\n".join(shown)


class RenderedBrandTests(TestCase):
    """Pages as served: no 'Horilla' in visible text or <title>."""

    @classmethod
    def setUpTestData(cls):
        from employee.models import Employee
        from horilla_auth.models import HorillaUser

        cls.user = HorillaUser.objects.create_superuser(
            username="brand-admin", email="brand@example.com", password="x"
        )
        Employee.objects.create(
            employee_user_id=cls.user,
            badge_id="BRAND1",
            employee_first_name="Brand",
            employee_last_name="Admin",
            email="brand@example.com",
            phone="0000000000",
        )

    def setUp(self):
        self.client.defaults["HTTP_HOST"] = "localhost"

    def assertNoBrand(self, url, response):
        self.assertLess(response.status_code, 500, url)
        text = visible(response.content.decode("utf-8", "replace"))
        match = re.search(r"(?i).{0,40}horilla.{0,40}", text)
        self.assertIsNone(match, f"{url}: …{match.group(0) if match else ''}…")

    def test_public_pages(self):
        for url in ("/login/", "/forgot-password/", "/404/"):
            self.assertNoBrand(url, self.client.get(url))

    def test_signed_in_pages(self):
        self.client.force_login(self.user)
        for url in (
            "/dashboard/",
            "/employee/employee-view/",
            "/settings/system-preferences-view/",
        ):
            self.assertNoBrand(url, self.client.get(url, follow=True))

    def test_title_fallback_is_canopi(self):
        from base.context_processors import white_labelling_company

        request = self.client.get("/login/").wsgi_request
        self.assertEqual(
            white_labelling_company(request)["white_label_company_name"], "Canopi"
        )

    def test_bot_user_displays_as_canopi_bot(self):
        from horilla_auth.models import HorillaUser

        bot = HorillaUser.objects.create_user(username="Horilla Bot", password="x")
        self.assertEqual(str(bot), "Canopi Bot")
        self.assertEqual(bot.get_full_name(), "Canopi Bot")

    def test_seeded_guided_tours_say_canopi(self):
        """Tour text lives in the database (seed migrations), not in templates."""
        from horilla_tour.models import Tour, TourStep

        for model in (Tour, TourStep):
            for field in ("title", "description"):
                with self.subTest(model=model.__name__, field=field):
                    self.assertFalse(
                        model.objects.filter(
                            **{f"{field}__contains": "Horilla"}
                        ).exists()
                    )


_GETTEXT_FUNCS = {
    "_",
    "gettext",
    "gettext_lazy",
    "gettext_noop",
    "ngettext",
    "ngettext_lazy",
    "pgettext",
    "pgettext_lazy",
    "ugettext",
    "ugettext_lazy",
}
_TRANS_TAG = re.compile(
    r"""{%\s*(?:trans|translate)\s+(["'])(.*?)\1|{%\s*blocktrans[^%]*%}(.*?){%\s*endblocktrans""",
    re.S,
)
ANY_CASE = re.compile(r"(?i)horilla")
# Setting and environment-variable names (HORILLA_DISABLED_APPS, ...) are operator
# configuration and keep their names (FR-017).
SETTING_NAME = re.compile(r"\bHORILLA_[A-Z_]+\b")


def _names_brand(value):
    return bool(ANY_CASE.search(SETTING_NAME.sub("", value)))


def translatable_hits():
    """Every translatable string, any case: these are always shown to people."""
    hits = []
    for path, rel in _iter_files({".py"}):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if name not in _GETTEXT_FUNCS:
                continue
            for arg in node.args:
                if (
                    isinstance(arg, ast.Constant)
                    and isinstance(arg.value, str)
                    and _names_brand(arg.value)
                ):
                    hits.append(f"{rel}:{node.lineno}: {arg.value[:80]!r}")
    for path, rel in _iter_files({".html"}):
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in _TRANS_TAG.finditer(text):
            value = match.group(2) or match.group(3) or ""
            if _names_brand(value):
                lineno = text.count("\n", 0, match.start()) + 1
                hits.append(f"{rel}:{lineno}: {value.strip()[:80]}")
    return hits


class TranslatableAndLabelTests(SimpleTestCase):
    def test_translatable_strings_any_case(self):
        hits = translatable_hits()
        self.assertEqual(hits, [], "Translatable 'horilla':\n" + "\n".join(hits))

    def test_model_and_app_display_names(self):
        from django.apps import apps

        names = [
            f"{m._meta.label}: {m._meta.verbose_name} / {m._meta.verbose_name_plural}"
            for m in apps.get_models()
            if ANY_CASE.search(f"{m._meta.verbose_name} {m._meta.verbose_name_plural}")
        ]
        names += [
            f"app {a.label}: {a.verbose_name}"
            for a in apps.get_app_configs()
            if ANY_CASE.search(str(a.verbose_name))
        ]
        self.assertEqual(names, [])

    def test_default_content_offered_to_users(self):
        """FAQs, mail templates and automations loaded from load_data/ by the UI."""
        for name in ("faq.json", "mail_templates.json", "mail_automations.json"):
            with self.subTest(file=name):
                text = (ROOT / "load_data" / name).read_text(encoding="utf-8")
                self.assertNotRegex(text, r"\bHorilla\b")
                self.assertNotIn("@horilla.com", text)


class ModelPickerLabelTests(SimpleTestCase):
    """Pickers that list models show display names, never internal labels."""

    def test_audit_history_model_choices(self):
        from horilla_audit.forms import model_choices

        labels = [label for _value, label in model_choices()]
        self.assertTrue(labels)
        self.assertEqual([label for label in labels if ANY_CASE.search(str(label))], [])

    def test_automation_model_choices(self):
        from horilla_automations.models import MODEL_CHOICES

        labels = [str(label) for _value, label in MODEL_CHOICES]
        self.assertTrue(labels)
        self.assertEqual([label for label in labels if ANY_CASE.search(label)], [])
