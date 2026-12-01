"""System actions show the "Canopi Bot" label (spec 001-ui-style, research R3).

The bot's stored username stays "Horilla Bot" (FR-017): scheduler code finds the bot
user by that username, so only the displayed label changes.
"""

from django.test import SimpleTestCase

from horilla_audit import activity_feed, methods


class BotLabelTests(SimpleTestCase):
    def test_missing_actor_is_canopi_bot(self):
        self.assertEqual(str(activity_feed._actor_name(None)), "Canopi Bot")

    def test_avatar_names_canopi_bot(self):
        self.assertIn("name=Canopi+Bot", activity_feed._actor_avatar(None))

    def test_history_methods_label(self):
        from horilla_views import history_methods

        source = open(history_methods.__file__, encoding="utf-8").read()
        self.assertIn("Canopi Bot", source)
        self.assertNotIn('"Horilla Bot"', source)

    def test_audit_methods_label(self):
        source = open(methods.__file__, encoding="utf-8").read()
        self.assertIn("Canopi Bot", source)
        self.assertNotIn('"Horilla Bot"', source)
