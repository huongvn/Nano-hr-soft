"""Actions on the Devices pages are buttons (owner request 2026-12-07)."""

from django.template import Context, Template
from django.test import SimpleTestCase


class ButtonTagTests(SimpleTestCase):
    def render(self, text):
        return Template("{% load device_ui %}" + text).render(Context())

    def test_kinds_and_sizes(self):
        html = self.render("{% btn %}|{% btn 'danger' 'md' %}|{% btn 'nope' 'nope' %}")
        small, danger, fallback = html.split("|")
        self.assertIn("border", small)
        self.assertIn("text-xs", small)
        self.assertIn("text-red-700", danger)
        self.assertIn("text-sm", danger)
        self.assertEqual(fallback, small)
