"""How right the accepted plates are (specs/008-plate-accuracy, US5)."""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from horilla.testkit.factories import make_company
from platecam.models import PlateCapture
from platecam.review import figures, settle

from .fixtures import make_role_user
from .test_views import ViewBase

MANAGE = ("biometric", "manage_access_control")


class AccuracyTests(ViewBase):
    def setUp(self):
        super().setUp()
        self.page = reverse("platecam-accuracy")
        self.sample = reverse("platecam-accuracy-sample")
        self.client.force_login(self.manager)

    def plate(self, number, accepted=True, **values):
        plate = f"30A-{number}"
        return self.capture(
            str(number),
            state="saved",
            plate=plate,
            plate_raw=plate,
            plate_key=f"30A{number}",
            image="platecam/captures/x.jpg",
            review="accepted" if accepted else "check",
            auto_accepted=accepted,
            **values,
        )

    def mark(self, capture, result, plate=""):
        url = reverse("platecam-accuracy-mark", args=[capture.pk])
        return self.client.post(url, {"result": result, "plate": plate})

    def test_figures_match_a_count_by_hand(self):
        accepted = [self.plate(n) for n in range(10, 16)]
        unsure = [self.plate(n, accepted=False) for n in range(20, 23)]
        self.capture("99", state="no_plate")
        self.plate(30, event_at=timezone.now() - timedelta(days=60))
        settle(accepted[0], "30A-99", self.manager)  # found wrong
        settle(accepted[1], "30A-11", self.manager)  # found right
        settle(unsure[0], "30A-77", self.manager)
        found = self.client.get(self.page).context["figures"]
        for name, expected in (
            ("plates", 9),
            ("accepted", 6),
            ("to_check", 3),
            ("waiting", 2),
            ("corrected", 1),
            ("checked", 0),
        ):
            self.assertEqual(found[name], expected, name)
        self.assertIsNone(found["right_share"])
        self.assertContains(self.client.get(self.page), "its accuracy is not known")

    def test_sample_counts_only_what_was_asked(self):
        right, wrong, unclear, _left = [self.plate(n) for n in range(10, 14)]
        self.plate(20, accepted=False)
        self.mark(right, "right")
        self.mark(wrong, "wrong", "30A-17")
        self.mark(unclear, "unclear")
        found = figures(PlateCapture.objects.all())
        self.assertEqual(
            (found["sample_right"], found["checked"], found["sample_unclear"]),
            (1, 2, 1),
        )
        self.assertEqual(found["right_share"], 50)
        self.assertLess(found["lowest_share"], 50)
        wrong.refresh_from_db()
        self.assertEqual((wrong.plate, wrong.review), ("30A-17", "settled"))
        unclear.refresh_from_db()
        self.assertEqual(unclear.review, "accepted")
        self.assertContains(self.client.get(self.page), "1 of 2 checked plates")

    def test_draws_accepted_plates_until_none_is_left(self):
        only = self.plate(10)
        self.plate(20, accepted=False)
        # Corrected by somebody who noticed: it was accepted and wrong all the same.
        settle(only, "30A-11", self.manager)
        response = self.client.get(self.sample)
        self.assertEqual(response.context["capture"], only)
        self.assertContains(response, "<strong>30A-10</strong>", html=True)
        self.mark(only, "wrong", "30A-11")
        self.assertContains(self.client.get(self.sample), "No accepted plate is left")

    def test_wrong_needs_the_plate_that_is_right(self):
        capture = self.plate(10)
        for plate in ("", "30A 10"):
            self.mark(capture, "wrong", plate)
            capture.refresh_from_db()
            self.assertEqual((capture.sample_result, capture.review), ("", "accepted"))

    def test_the_period_is_kept_from_plate_to_plate(self):
        capture = self.plate(10)
        url = reverse("platecam-accuracy-mark", args=[capture.pk])
        response = self.client.post(
            url + "?date_from=2026-01-01&date_to=x", {"result": "right"}
        )
        self.assertRedirects(response, self.sample + "?date_from=2026-01-01")

    def test_rights_and_company(self):
        capture = self.plate(10)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.page).context["figures"]["plates"], 1)
        self.assertNotContains(self.client.get(self.page), "Check a sample")
        self.mark(capture, "right")
        foreign = make_role_user("foreign", make_company("Elsewhere Ltd"), MANAGE)
        self.client.force_login(foreign)
        self.assertEqual(self.client.get(self.page).context["figures"]["plates"], 0)
        self.mark(capture, "right")
        capture.refresh_from_db()
        self.assertEqual(capture.sample_result, "")
        nobody = make_role_user("nobody", self.company)
        self.client.force_login(nobody)
        self.assertNotIn("figures", self.client.get(self.page).context or {})
