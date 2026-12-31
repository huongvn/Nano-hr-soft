"""Vehicle registry and plate matching (T005)."""

from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from horilla.testkit.factories import make_company, make_employee
from platecam.models import PlateCapture, PlateVehicle
from platecam.plates import match_vehicle

from .fixtures import (
    make_camera,
    make_log,
    make_pairing,
    make_role_user,
    make_terminal,
    make_vehicle,
    temp_media,
)


class RegistryModelTests(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Registry Ltd")
        self.employee = make_employee(company=self.company, email="a@reg.test")

    def test_plate_is_cleaned_and_normalised(self):
        vehicle = make_vehicle(
            self.company, plate=" 30a-123.45 ", employee=self.employee
        )
        self.assertEqual(vehicle.plate, "30A-123.45")
        self.assertEqual(vehicle.plate_key, "30A12345")

    def test_match_vehicle_rules(self):
        vehicle = make_vehicle(self.company, plate="30A-123.45")
        camera = make_camera("Gate", self.company)
        terminal = make_terminal("REG-FID", company=self.company)
        make_pairing(camera, terminal, "recognition")
        make_log(terminal)
        capture = PlateCapture.objects.get()
        capture.company_id = self.company
        capture.plate = "30A-123.45"
        capture.plate_key = "30A12345"
        capture.low_confidence = False
        self.assertEqual(match_vehicle(capture), vehicle)
        capture.low_confidence = True
        self.assertIsNone(match_vehicle(capture))
        capture.low_confidence = False
        capture.plate_key = ""
        self.assertIsNone(match_vehicle(capture))
        capture.plate_key = "30A12345"
        PlateVehicle.objects.filter(pk=vehicle.pk).update(enabled=False)
        self.assertIsNone(match_vehicle(capture))
        PlateVehicle.objects.filter(pk=vehicle.pk).update(enabled=True)
        other = make_company("Other Registry Ltd")
        capture.company_id = other
        self.assertIsNone(match_vehicle(capture))


class RegistryViewTests(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Registry Views Ltd")
        self.terminal = make_terminal("REG-FID-1", company=self.company)
        self.camera = make_camera("Gate", self.company)
        self.manager = make_role_user(
            "regmgr",
            self.company,
            ("attendance", "view_attendance"),
            ("biometric", "manage_access_control"),
        )
        self.viewer = make_role_user(
            "regview", self.company, ("attendance", "view_attendance")
        )
        self.nobody = make_role_user("regnobody", self.company)
        self.employee = make_employee(company=self.company, email="e@regview.test")
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)

    def add_vehicle(self, plate="30A-123.45", **extra):
        data = {
            "plate": plate,
            "company_id": self.company.pk,
            "employee": self.employee.pk,
            "note": "",
            "enabled": "on",
        }
        data.update(extra)
        return self.client.post(reverse("platecam-vehicle-add"), data)

    def test_registry_add_edit_toggle_delete(self):
        self.client.force_login(self.manager)
        response = self.add_vehicle()
        self.assertEqual(response.status_code, 302)
        vehicle = PlateVehicle.objects.get()
        self.assertEqual(
            (vehicle.plate, vehicle.employee_id), ("30A-123.45", self.employee.pk)
        )

        response = self.client.post(
            reverse("platecam-vehicle-edit", args=[vehicle.pk]),
            {
                "plate": "30A 123.45",
                "company_id": self.company.pk,
                "employee": self.employee.pk,
                "note": "White Vios",
                "enabled": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        vehicle.refresh_from_db()
        self.assertEqual((vehicle.plate_key, vehicle.note), ("30A12345", "White Vios"))

        self.client.post(reverse("platecam-vehicle-toggle", args=[vehicle.pk]))
        vehicle.refresh_from_db()
        self.assertFalse(vehicle.enabled)
        self.client.post(reverse("platecam-vehicle-delete", args=[vehicle.pk]))
        self.assertFalse(PlateVehicle.objects.exists())

    def test_duplicate_normalised_plate_in_a_company_is_refused(self):
        self.client.force_login(self.manager)
        self.add_vehicle("30A-123.45")
        response = self.add_vehicle("30a 12345")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already in the registry")
        self.assertEqual(PlateVehicle.objects.count(), 1)
        other = make_company("Registry Other Ltd")
        response = self.client.post(
            reverse("platecam-vehicle-add"),
            {
                "plate": "30A-123.45",
                "company_id": other.pk,
                "employee": self.employee.pk,
                "enabled": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PlateVehicle.objects.count(), 2)

    def test_registry_permissions_and_scoping(self):
        vehicle = make_vehicle(self.company, "30A-123.45", self.employee)
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("platecam-vehicles"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, reverse("platecam-vehicle-add"))
        response = self.client.post(
            reverse("platecam-vehicle-toggle", args=[vehicle.pk])
        )
        self.assertIn(response.status_code, (302, 403))
        vehicle.refresh_from_db()
        self.assertTrue(vehicle.enabled)

        self.client.force_login(self.nobody)
        response = self.client.get(reverse("platecam-vehicles"))
        self.assertIn(response.status_code, (302, 403))

        other = make_company("Hidden Registry Ltd")
        hidden = make_vehicle(other, "51C-999.99")
        self.client.force_login(self.manager)
        session = self.client.session
        session["selected_company"] = str(self.company.pk)
        session.save()
        response = self.client.get(reverse("platecam-vehicles"))
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, hidden.plate)

    def test_search_filters_registry(self):
        make_vehicle(self.company, "30A-123.45", self.employee, note="White Vios")
        make_vehicle(self.company, "51C-999.99", self.employee, note="Blue")
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("platecam-vehicles"), {"q": "vios"})
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, "51C-999.99")
        response = self.client.get(reverse("platecam-vehicles"), {"q": "30a12345"})
        self.assertContains(response, "30A-123.45")

    def test_search_by_employee_and_symbol_only_search(self):
        owner = make_employee(
            company=self.company, email="hoa@regview.test", first_name="Hoa"
        )
        make_vehicle(self.company, "30A-123.45", owner)
        make_vehicle(self.company, "51C-999.99")
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("platecam-vehicles"), {"q": "hoa"})
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, "51C-999.99")
        response = self.client.get(reverse("platecam-vehicles"), {"q": "@@"})
        self.assertNotContains(response, "30A-123.45")
        self.assertNotContains(response, "51C-999.99")


class RematchTests(TestCase):
    """Registry changes reach the captures that already exist (FR-011)."""

    def setUp(self):
        self.company = make_company("Rematch Ltd")

    def capture(self, plate="30A-123.45", company=None, **extra):
        return PlateCapture.objects.create(
            company_id=company or self.company,
            event_at=timezone.now(),
            state="saved",
            plate=plate,
            plate_key="".join(c for c in plate if c.isalnum()),
            **extra,
        )

    def vehicle_of(self, capture):
        capture.refresh_from_db()
        return capture.vehicle_id

    def test_new_vehicle_matches_old_captures(self):
        capture = self.capture()
        low = self.capture(low_confidence=True)
        other = self.capture(company=make_company("Rematch Other Ltd"))
        vehicle = make_vehicle(self.company, "30a 12345")
        self.assertEqual(self.vehicle_of(capture), vehicle.pk)
        self.assertIsNone(self.vehicle_of(low))
        self.assertIsNone(self.vehicle_of(other))

    def test_changed_plate_moves_the_match(self):
        first, second = self.capture(), self.capture("51C-999.99")
        vehicle = make_vehicle(self.company, "30A-123.45")
        vehicle.plate = "51C-999.99"
        vehicle.save()
        self.assertIsNone(self.vehicle_of(first))
        self.assertEqual(self.vehicle_of(second), vehicle.pk)

    def test_disabled_vehicle_keeps_history_but_takes_no_new_match(self):
        old = self.capture()
        vehicle = make_vehicle(self.company, "30A-123.45")
        vehicle.enabled = False
        vehicle.save(update_fields=["enabled"])
        new = self.capture()
        vehicle.save()
        self.assertEqual(self.vehicle_of(old), vehicle.pk)
        self.assertIsNone(self.vehicle_of(new))
