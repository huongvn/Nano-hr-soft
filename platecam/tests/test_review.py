"""Plates that need a person (specs/008-plate-accuracy, US1, US3, US4)."""

from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from horilla.testkit.factories import make_company, make_employee
from platecam import worker
from platecam.models import PlateCapture, PlatePhoto, PlateReading
from platecam.review import suggest_plate

from .fixtures import make_camera, make_role_user, make_vehicle, ocr_reading
from .test_views import ViewBase

MANAGE = ("biometric", "manage_access_control")


class SuggestionTests(ViewBase):
    def seen(self, key="59T160811"):
        return PlateCapture(
            company_id=self.company, employee=self.employee, plate_key=key
        )

    def test_the_persons_plate_one_character_away(self):
        make_vehicle(self.company, "59Y1-608.11", self.employee)
        make_vehicle(self.company, "51K-387.96", self.employee)
        self.assertEqual(suggest_plate(self.seen()), "59Y1-608.11")
        self.assertEqual(suggest_plate(self.seen("59Y16081")), "59Y1-608.11")
        self.assertEqual(suggest_plate(self.seen("59T160812")), "")

    def test_never_a_guess(self):
        friend = make_employee(company=self.company, email="minh@review.test")
        make_vehicle(self.company, "59Y1-608.11", friend)
        self.assertEqual(suggest_plate(self.seen()), "", "somebody else's plate")
        mine = make_vehicle(self.company, "59X1-608.11", self.employee)
        self.assertEqual(suggest_plate(self.seen()), "59X1-608.11")
        make_vehicle(self.company, "59Z1-608.11", self.employee)
        self.assertEqual(suggest_plate(self.seen()), "", "two are as near")
        mine.enabled = False
        mine.save()
        self.assertEqual(suggest_plate(self.seen()), "59Z1-608.11")
        make_vehicle(self.company, "59T1-608.11", friend)
        self.assertEqual(suggest_plate(self.seen()), "", "exactly a registered plate")
        nobody = self.seen()
        nobody.employee = None
        self.assertEqual(suggest_plate(nobody), "")

    def read(self, reading):
        capture = self.capture(state="ocr_queued", image="platecam/captures/x.jpg")
        with patch("platecam.worker.recognize_image", return_value=reading):
            worker.run_ocr_once()
        capture.refresh_from_db()
        return capture

    def test_a_mistake_both_models_share_is_not_accepted(self):
        make_vehicle(self.company, "59Y1-608.11", self.employee)
        capture = self.read(ocr_reading("59T1-608.11", 0.99))
        self.assertEqual(
            (capture.review, capture.review_reasons, capture.suggested_plate),
            ("check", ["registered"], "59Y1-608.11"),
        )
        self.assertFalse(capture.auto_accepted)
        self.assertIsNone(capture.vehicle)

    def test_a_registered_plate_is_accepted_for_its_owner_or_another(self):
        friend = make_employee(company=self.company, email="minh@review.test")
        make_vehicle(self.company, "59Y1-608.11", self.employee)
        make_vehicle(self.company, "59T1-608.11", friend)
        capture = self.read(ocr_reading("59T1-608.11"))
        self.assertEqual(capture.review, "accepted")
        self.assertTrue(capture.is_other_owner)


class SettleTests(ViewBase):
    def setUp(self):
        super().setUp()
        self.vehicle = make_vehicle(self.company, "59Y1-608.11", self.employee)
        self.unsure = self.capture(
            state="saved",
            plate="59T1-608.11",
            plate_raw="59T1-608.11",
            plate_key="59T160811",
            review="check",
            review_reasons=["differ", "registered"],
            suggested_plate="59Y1-608.11",
        )
        self.list = reverse("platecam-captures") + "?match=check"
        self.url = reverse("platecam-capture-correct", args=[self.unsure.pk])
        self.client.force_login(self.manager)

    def listed(self):
        page = self.client.get(self.list)
        return [event.pk for event in page.context["page"]], page

    def test_filter_lists_them_with_their_number(self):
        self.capture("2", state="saved", plate="30A-1", plate_key="30A1")
        found, page = self.listed()
        self.assertEqual(found, [self.unsure.pk])
        self.assertContains(page, "Needs checking (1)")
        for text in (
            "The two readings differ",
            "Use 59Y1-608.11",
            "Confirm 59T1-608.11",
        ):
            self.assertContains(page, text)
        detail = self.client.get(reverse("platecam-capture", args=[self.unsure.pk]))
        self.assertContains(detail, "One character away from the registered plate")

    def test_it_is_neither_matched_nor_unknown(self):
        self.assertFalse(PlateCapture.objects.get(pk=self.unsure.pk).vehicle)
        page = self.client.get(reverse("platecam-captures"), {"match": "unknown"})
        self.assertEqual(list(page.context["page"]), [])
        make_vehicle(self.company, "59T1-608.11")  # registering it changes nothing
        self.unsure.refresh_from_db()
        self.assertIsNone(self.unsure.vehicle)

    def test_one_press_settles_and_returns_to_the_list(self):
        response = self.client.post(
            self.url, {"plate": "59Y1-608.11", "next": self.list}
        )
        self.assertRedirects(response, self.list)
        self.unsure.refresh_from_db()
        self.assertEqual(
            (self.unsure.review, self.unsure.plate, self.unsure.plate_raw),
            ("settled", "59Y1-608.11", "59T1-608.11"),
        )
        self.assertEqual(self.unsure.vehicle, self.vehicle)
        self.assertEqual(self.unsure.corrected_by, self.manager)
        reading = PlateReading.objects.get(kind="manual")
        self.assertEqual(
            (reading.plate, reading.by_user), ("59Y1-608.11", self.manager)
        )
        self.assertEqual(self.listed()[0], [])

    def test_confirming_the_shown_plate(self):
        self.client.post(self.url, {"plate": self.unsure.plate})
        self.unsure.refresh_from_db()
        self.assertEqual((self.unsure.review, self.unsure.vehicle), ("settled", None))

    def test_never_sent_to_another_site(self):
        response = self.client.post(
            self.url, {"plate": "30A-1", "next": "https://evil.example/x"}
        )
        self.assertRedirects(
            response, reverse("platecam-capture", args=[self.unsure.pk])
        )

    def test_viewers_see_but_cannot_settle(self):
        self.client.force_login(self.viewer)
        found, page = self.listed()
        self.assertEqual(found, [self.unsure.pk])
        self.assertNotContains(page, "Confirm 59T1-608.11")
        self.client.post(self.url, {"plate": "30A-1"})
        self.assertNotEqual(self.client.get(self.url).status_code, 200)
        self.unsure.refresh_from_db()
        self.assertEqual(self.unsure.review, "check")

    def test_read_again_starts_afresh(self):
        PlateCapture.objects.filter(pk=self.unsure.pk).update(
            image="platecam/captures/x.jpg"
        )
        PlatePhoto.objects.create(
            capture=self.unsure, number=2, image="platecam/captures/y.jpg"
        )
        self.client.post(reverse("platecam-capture-reread", args=[self.unsure.pk]))
        with patch(
            "platecam.worker.recognize_image", return_value=ocr_reading("51K-387.96")
        ) as read:
            worker.run_until_idle()
        self.assertEqual(read.call_count, 2)
        self.unsure.refresh_from_db()
        self.assertEqual(
            (self.unsure.review, self.unsure.reading_round), ("accepted", 2)
        )

    def test_photos_of_the_capture_follow_its_rights(self):
        from platecam.media_rules import capture_rule

        PlatePhoto.objects.create(
            capture=self.unsure, number=2, image="platecam/captures/y.jpg"
        )
        stranger = make_role_user("stranger", make_company("Elsewhere Ltd"))
        self.assertTrue(capture_rule(self.viewer, "platecam/captures/y.jpg"))
        self.assertFalse(capture_rule(stranger, "platecam/captures/y.jpg"))

    def test_other_companies_see_nothing(self):
        other = make_company("Elsewhere Ltd")
        make_camera("Theirs", other)
        self.client.force_login(make_role_user("foreign", other, MANAGE))
        found, page = self.listed()
        self.assertEqual(found, [])
        self.assertContains(page, "Needs checking (0)")
        self.client.post(self.url, {"plate": "30A-1"})
        self.unsure.refresh_from_db()
        self.assertEqual(self.unsure.review, "check")


class OldRowsTests(ViewBase):
    """The data step of migration 0004 (FR-015)."""

    def test_old_captures_get_a_status(self):
        # The column is gone by now: stand in for it with one that can be filtered.
        step = import_module("platecam.migrations.0004_plate_review")
        accepted = self.capture("1", plate="30A-1", plate_key="30A1")
        low = self.capture("2", plate="30A-2", plate_key="30A2", several_plates=True)
        corrected = self.capture(
            "3", plate="30A-3", plate_key="30A3", corrected_at=timezone.now()
        )
        nothing = self.capture("4")
        manager = PlateCapture._base_manager

        class Renamed:
            @staticmethod
            def exclude(**kwargs):
                return Renamed.wrap(manager.exclude(**kwargs))

            @staticmethod
            def wrap(query):
                def find(low_confidence=None, **kwargs):
                    if low_confidence is not None:
                        kwargs["several_plates"] = low_confidence
                    return query.filter(**kwargs)

                return SimpleNamespace(filter=find)

        fake = SimpleNamespace(
            get_model=lambda *names: SimpleNamespace(_base_manager=Renamed)
        )
        self.assertTrue(apps.is_installed("platecam"))
        step.keep_what_is_known(fake, None)
        for capture, expected in (
            (accepted, ("accepted", [], True)),
            (low, ("check", ["low"], False)),
            (corrected, ("settled", [], True)),
            (nothing, ("", [], False)),
        ):
            capture.refresh_from_db()
            self.assertEqual(
                (capture.review, capture.review_reasons, capture.auto_accepted),
                expected,
            )
