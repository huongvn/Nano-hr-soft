"""Direction of a recognition from the cameras that read a plate (US4/AC8, FR-025)."""

from types import SimpleNamespace

from django.test import SimpleTestCase
from django.urls import reverse

from platecam.models import PlateCamera, PlateCapture
from platecam.plates import event_direction

from .fixtures import make_camera, make_log, make_pairing, make_vehicle
from .test_views import ViewBase

ME, OTHER = 7, 8


def seen(direction, plate="", owner=None, state="saved", check=False, suggested=""):
    vehicle = SimpleNamespace(employee_id=owner) if owner else None
    return SimpleNamespace(
        direction=direction,
        plate_key=plate,
        vehicle=vehicle,
        state=state,
        needs_checking=check,
        suggested_plate=suggested,
    )


class EventDirectionTests(SimpleTestCase):
    def check(self, expected, *captures, employee=ME):
        self.assertEqual(event_direction(captures, employee), expected)

    def test_the_camera_that_read_a_plate_decides(self):
        self.check("in", seen("in", "30A1"), seen("out", state="no_plate"))
        self.check("out", seen("in", state="failed"), seen("out", "30A1"))

    def test_both_read_the_registered_vehicle_decides(self):
        self.check("out", seen("in", "51C2", OTHER), seen("out", "30A1", ME))
        self.check("in", seen("in", "30A1", ME), seen("out", "51C2"))

    def test_both_read_and_nothing_tells_them_apart(self):
        self.check("check", seen("in", "30A1"), seen("out", "51C2"))
        self.check("check", seen("in", "30A1", ME), seen("out", "51C2", ME))
        self.check(
            "check", seen("in", "30A1", OTHER), seen("out", "51C2"), employee=None
        )

    def test_no_plate_or_no_declared_way_is_unknown(self):
        self.check("unknown", seen("in", state="no_plate"), seen("out", state="failed"))
        self.check("unknown", seen("", "30A1"))
        self.check("in", seen("", "51C2"), seen("in", "30A1"))

    def test_waits_until_every_photo_is_read(self):
        self.check("reading", seen("in", "30A1"), seen("out", state="ocr_queued"))
        # A camera without a declared way cannot change the answer.
        self.check("in", seen("in", "30A1"), seen("", state="queued"))

    def test_a_plate_that_needs_checking_is_not_relied_on(self):
        """008, FR-003."""
        unsure = seen("in", "30A1", check=True)
        self.check("check", unsure, seen("out", state="no_plate"))
        self.check("check", unsure, seen("out", "51C2"))
        self.check("out", unsure, seen("out", "30A9", ME))
        suggested = seen("in", "30A1", check=True, suggested="30A7")
        self.check("in_check", suggested, seen("out", state="no_plate"))
        self.check("in_check", suggested, seen("out", "51C2", OTHER))
        self.check(
            "check", suggested, seen("out", "30A2", check=True, suggested="30A7")
        )

    def test_two_cameras_on_the_same_way(self):
        self.check("in", seen("in", "30A1"), seen("in", "30A1"))


class DirectionScreenTests(ViewBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.manager)

    def test_camera_form_saves_the_way(self):
        self.client.post(
            reverse("platecam-camera-edit", args=[self.camera.pk]),
            {
                "name": "Gate cam",
                "company_id": self.company.pk,
                "mode": "http",
                "address": self.camera.address,
                "direction": "out",
                "enabled": "on",
            },
        )
        self.camera.refresh_from_db()
        self.assertEqual(self.camera.direction, "out")

    def test_list_and_detail_show_the_direction(self):
        PlateCamera.objects.filter(pk=self.camera.pk).update(direction="in")
        self.camera.refresh_from_db()
        out = make_camera("Out cam", self.company, direction="out")
        make_pairing(self.camera, self.terminal)
        make_pairing(out, self.terminal)
        log = make_log(self.terminal, employee=self.employee)
        mine = make_vehicle(self.company, "30A-123.45", self.employee)
        captures = {c.direction: c for c in log.plate_captures.all()}
        self.assertEqual(set(captures), {"in", "out"})
        PlateCapture.objects.filter(log=log).update(state="no_plate")
        PlateCapture.objects.filter(pk=captures["out"].pk).update(
            state="saved", plate="30A-123.45", plate_key="30A12345", vehicle=mine
        )
        # Later changes to the camera do not rewrite history.
        PlateCamera.objects.filter(pk=out.pk).update(direction="in")
        response = self.client.get(reverse("platecam-captures"))
        self.assertEqual(response.context["page"].object_list[0].way, "out")
        self.assertContains(response, 'data-direction="out"')
        response = self.client.get(
            reverse("platecam-capture", args=[captures["in"].pk])
        )
        self.assertContains(response, 'data-direction="out"')
