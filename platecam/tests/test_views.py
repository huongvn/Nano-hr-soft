"""Plate-camera screens: captures, cameras, pairings, permissions (T013)."""

from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from horilla.testkit.factories import make_company, make_employee
from platecam import worker
from platecam.models import (
    CameraPairing,
    PlateCamera,
    PlateCapture,
    PlateReading,
    PlateVehicle,
)
from platecam.ocr import OcrUnavailable
from platecam.snapshots import SnapshotError

from .fixtures import (
    jpeg_bytes,
    make_camera,
    make_log,
    make_pairing,
    make_role_user,
    make_terminal,
    make_vehicle,
    ocr_reading,
    temp_media,
)


class ViewBase(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Views Ltd")
        self.terminal = make_terminal("VIEW-FID", company=self.company)
        self.camera = make_camera("Gate cam", self.company, password="supersecret")
        self.manager = make_role_user(
            "viewmgr",
            self.company,
            ("attendance", "view_attendance"),
            ("biometric", "manage_access_control"),
        )
        self.viewer = make_role_user(
            "viewonly", self.company, ("attendance", "view_attendance")
        )
        self.employee = make_employee(
            company=self.company, email="lan@views.test", first_name="Lan"
        )

    def capture(self, user_id="1001", **overrides):
        CameraPairing.objects.entire().get_or_create(
            camera=self.camera,
            terminal=self.terminal,
            event_kind="recognition",
            defaults={"company_id": self.company},
        )
        make_log(self.terminal, user_id=user_id, employee=self.employee)
        capture = PlateCapture.objects.order_by("pk").last()
        if overrides:
            PlateCapture.objects.filter(pk=capture.pk).update(**overrides)
            capture.refresh_from_db()
        return capture


class CaptureScreenTests(ViewBase):
    def test_captures_list_and_filters(self):
        first = self.capture(
            "1001",
            state="saved",
            plate="30A-123.45",
            plate_key="30A12345",
            image="platecam/captures/a.jpg",
        )
        vehicle = make_vehicle(self.company, "30A-123.45", self.employee)
        PlateCapture.objects.filter(pk=first.pk).update(vehicle=vehicle)
        second = self.capture(
            "1002",
            state="saved",
            plate="51C-999.99",
            plate_key="51C99999",
            image="platecam/captures/b.jpg",
        )
        PlateCapture.objects.filter(pk=second.pk).update(
            event_at=timezone.now() - timedelta(days=3), employee=None
        )
        self.client.force_login(self.viewer)
        url = reverse("platecam-captures")
        response = self.client.get(url)
        self.assertContains(response, "30A-123.45")
        self.assertContains(response, "51C-999.99")
        response = self.client.get(url, {"plate": "30a12345"})
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, "51C-999.99")
        response = self.client.get(url, {"employee": self.employee.pk})
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, "51C-999.99")
        response = self.client.get(url, {"match": "matched"})
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, "51C-999.99")
        response = self.client.get(url, {"match": "unknown"})
        self.assertContains(response, "51C-999.99")
        self.assertNotContains(response, "30A-123.45")
        response = self.client.get(url, {"camera": self.camera.pk})
        self.assertContains(response, "30A-123.45")
        today = timezone.localdate()
        response = self.client.get(url, {"date_from": today.isoformat()})
        self.assertContains(response, "30A-123.45")
        self.assertNotContains(response, "51C-999.99")
        response = self.client.get(
            url, {"date_to": (today - timedelta(days=1)).isoformat()}
        )
        self.assertNotContains(response, "30A-123.45")

    def make_event(self, user_id="2001", **photo):
        """One recognition with a FaceID photo and two camera captures."""
        out = make_camera("Out cam", self.company)
        make_pairing(out, self.terminal)
        first = self.capture(
            user_id,
            state="saved",
            plate="30A-123.45",
            plate_key="30A12345",
            image="platecam/captures/in.jpg",
        )
        log = first.log
        type(log).objects.filter(pk=log.pk).update(
            snapshot="biometric/ebknlog/snapshot/face.jpg"
        )
        by_camera = {c.camera_id: c for c in log.plate_captures.all()}
        PlateCapture.objects.filter(log=log).update(plate="", plate_key="", image="")
        PlateCapture.objects.filter(pk=by_camera[self.camera.pk].pk).update(
            state="saved",
            plate="30A-123.45",
            plate_key="30A12345",
            image="platecam/captures/in.jpg",
        )
        PlateCapture.objects.filter(pk=by_camera[out.pk].pk).update(
            state="failed", last_error="The camera did not answer in time."
        )
        return log, out

    def test_one_entry_per_recognition_with_every_photo(self):
        log, out = self.make_event()
        self.client.force_login(self.viewer)
        url = reverse("platecam-captures")
        # Also when the filter matches only one of the two cameras.
        for query in ({}, {"plate": "30A123"}, {"camera": out.pk}):
            with self.subTest(query):
                response = self.client.get(url, query)
                self.assertEqual(len(response.context["page"].object_list), 1)
                self.assertContains(response, "/biometric/ebknlog/snapshot/face.jpg")
                self.assertContains(response, "/platecam/captures/in.jpg")
                self.assertContains(response, "The camera did not answer in time.")
                self.assertContains(response, "30A-123.45")
        self.assertEqual(
            len(self.client.get(url, {"plate": "99"}).context["page"].object_list), 0
        )

    def test_every_photo_has_a_zoom_button(self):
        self.make_event()
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("platecam-captures"))
        # The FaceID photo and one camera; the camera without a photo has none.
        self.assertContains(response, "data-zoom=", count=2)
        self.assertContains(response, 'data-zoom="Gate cam')
        self.assertContains(response, '<dialog id="photoZoom"', count=1)

    def test_face_photo_needs_the_attendance_permission(self):
        self.make_event()
        guard = make_role_user(
            "guard", self.company, ("biometric", "manage_access_control")
        )
        self.client.force_login(guard)
        response = self.client.get(reverse("platecam-captures"))
        self.assertContains(response, "/platecam/captures/in.jpg")
        self.assertNotContains(response, "face.jpg")

    def test_capture_whose_recognition_is_gone_stays_listed(self):
        for user_id in ("3001", "3002"):
            self.capture(user_id, state="saved", plate="51C-1", plate_key="51C1")
        PlateCapture.objects.update(log=None)
        self.client.force_login(self.viewer)
        page = self.client.get(reverse("platecam-captures")).context["page"]
        self.assertEqual(len(page.object_list), 2)

    def test_list_does_not_query_per_entry(self):
        self.client.force_login(self.viewer)
        url = reverse("platecam-captures")
        self.capture("4000")
        self.client.get(url)
        with CaptureQueriesContext(connection) as one:
            self.client.get(url)
        for user_id in range(4001, 4006):
            self.capture(str(user_id))
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertLessEqual(len(many), len(one) + 1)

    def test_capture_detail_and_read_only_view(self):
        capture = self.capture(
            state="saved",
            plate="30A-123.45",
            plate_key="30A12345",
            image="platecam/captures/a.jpg",
        )
        self.client.force_login(self.manager)
        response = self.client.get(reverse("platecam-capture", args=[capture.pk]))
        self.assertContains(response, "30A-123.45")
        self.assertContains(response, "Gate cam")
        self.assertContains(response, "VIEW-FID")
        self.assertContains(response, "Correct plate")
        self.assertContains(response, "Read again")
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("platecam-capture", args=[capture.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response, reverse("platecam-capture-correct", args=[capture.pk])
        )
        self.assertNotContains(
            response, reverse("platecam-capture-reread", args=[capture.pk])
        )

    def test_correct_plate_records_reading_and_rematches(self):
        capture = self.capture(
            state="saved",
            plate="30A 123",
            plate_key="30A123",
            review="check",
            review_reasons=["low"],
        )
        vehicle = make_vehicle(self.company, "30A-123.45", self.employee)
        self.client.force_login(self.manager)
        url = reverse("platecam-capture-correct", args=[capture.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url, {"plate": "30a-123.45"})
        self.assertEqual(response.status_code, 302)
        capture.refresh_from_db()
        self.assertEqual(
            (
                capture.plate,
                capture.plate_key,
                capture.needs_checking,
                capture.vehicle_id,
            ),
            ("30A-123.45", "30A12345", False, vehicle.pk),
        )
        self.assertEqual(capture.corrected_by, self.manager)
        self.assertIsNotNone(capture.corrected_at)
        reading = PlateReading.objects.get()
        self.assertEqual(
            (reading.kind, reading.plate, reading.by_user),
            ("manual", "30A-123.45", self.manager),
        )
        # An empty plate is refused and changes nothing.
        self.client.post(url, {"plate": "  "})
        self.assertEqual(capture.readings.count(), 1)

    def test_viewer_cannot_correct_or_reread(self):
        capture = self.capture(state="saved", plate="30A-123", plate_key="30A123")
        self.client.force_login(self.viewer)
        response = self.client.post(
            reverse("platecam-capture-correct", args=[capture.pk]),
            {"plate": "30A-999.99"},
        )
        self.assertIn(response.status_code, (302, 403))
        capture.refresh_from_db()
        self.assertEqual(capture.plate, "30A-123")
        response = self.client.post(
            reverse("platecam-capture-reread", args=[capture.pk])
        )
        self.assertIn(response.status_code, (302, 403))
        capture.refresh_from_db()
        self.assertNotEqual(capture.state, "ocr_queued")

    def test_reread_requeues_and_worker_keeps_history(self):
        capture = self.capture()
        with patch("platecam.worker.fetch_snapshot", return_value=jpeg_bytes()), patch(
            "platecam.worker.recognize_image",
            return_value=ocr_reading("30A-123.45", 0.9, model_version="vn-1"),
        ):
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(capture.state, "saved")
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("platecam-capture-reread", args=[capture.pk])
        )
        self.assertEqual(response.status_code, 302)
        capture.refresh_from_db()
        self.assertEqual(capture.state, "ocr_queued")
        with patch(
            "platecam.worker.recognize_image",
            return_value=ocr_reading("30A-123.46", 0.95, model_version="vn-2"),
        ):
            worker.run_until_idle()
        capture.refresh_from_db()
        self.assertEqual(
            (capture.plate, capture.ocr_model), ("30A-123.46", "vn-2 + vn-second")
        )
        self.assertEqual(
            list(capture.readings.values_list("kind", "plate", "model_version")),
            [
                ("ocr", "30A-123.45", "vn-1"),
                ("ocr", "30A-123.45", "vn-second"),
                ("ocr", "30A-123.46", "vn-2"),
                ("ocr", "30A-123.46", "vn-second"),
            ],
        )

    def test_reread_without_photo_shows_an_error(self):
        capture = self.capture(state="no_plate")
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("platecam-capture-reread", args=[capture.pk]), follow=True
        )
        self.assertContains(response, "There is no photo to read.")
        capture.refresh_from_db()
        self.assertNotEqual(capture.state, "ocr_queued")

    def test_add_vehicle_from_capture(self):
        capture = self.capture(state="saved", plate="30A-123.45", plate_key="30A12345")
        self.client.force_login(self.manager)
        url = reverse("platecam-capture-vehicle", args=[capture.pk])
        self.client.post(
            url,
            {
                "plate": "30A-123.45",
                "company_id": self.company.pk,
                "employee": self.employee.pk,
                "note": "White",
                "enabled": "on",
            },
        )
        vehicle = PlateVehicle.objects.get()
        capture.refresh_from_db()
        self.assertEqual(capture.vehicle_id, vehicle.pk)
        self.assertEqual(
            (vehicle.employee_id, vehicle.note), (self.employee.pk, "White")
        )
        # Duplicate refused with a message; no second row.
        self.client.post(
            url,
            {"plate": "30a 12345", "company_id": self.company.pk, "enabled": "on"},
        )
        self.assertEqual(PlateVehicle.objects.count(), 1)


class CameraScreenTests(ViewBase):
    def test_camera_screens_and_crud(self):
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("platecam-cameras"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Gate cam")
        self.assertNotContains(response, reverse("platecam-camera-add"))
        response = self.client.get(reverse("platecam-camera", args=[self.camera.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "supersecret")
        self.assertNotContains(
            response, reverse("platecam-camera-test", args=[self.camera.pk])
        )

        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("platecam-camera-add"),
            {
                "name": "Back gate",
                "mode": "rtsp",
                "address": "rtsp://cam/stream",
                "username": "u",
                "password": "supersecret2",
                "company_id": self.company.pk,
                "enabled": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        added = PlateCamera.objects.get(name="Back gate")
        self.assertEqual(
            (added.mode, added.password, added.enabled), ("rtsp", "supersecret2", True)
        )
        response = self.client.get(reverse("platecam-camera", args=[added.pk]))
        self.assertNotContains(response, "supersecret2")

        response = self.client.post(
            reverse("platecam-camera-edit", args=[added.pk]),
            {
                "name": "Back gate 2",
                "mode": "rtsp",
                "address": "rtsp://cam/stream",
                "username": "u",
                "password": "",
                "company_id": self.company.pk,
                "enabled": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        added.refresh_from_db()
        self.assertEqual((added.name, added.password), ("Back gate 2", "supersecret2"))
        self.client.post(reverse("platecam-camera-toggle", args=[added.pk]))
        added.refresh_from_db()
        self.assertFalse(added.enabled)
        self.client.post(reverse("platecam-camera-delete", args=[added.pk]))
        self.assertFalse(PlateCamera.objects.filter(pk=added.pk).exists())

    def test_camera_test_action(self):
        self.client.force_login(self.manager)
        url = reverse("platecam-camera-test", args=[self.camera.pk])
        with patch("platecam.views.fetch_snapshot", return_value=jpeg_bytes()), patch(
            "platecam.views.recognize_image",
            return_value=ocr_reading("30A-123.45", 0.92, model_version="vn-1"),
        ):
            response = self.client.post(url, follow=True)
        self.assertContains(response, "30A-123.45")
        self.camera.refresh_from_db()
        self.assertTrue(self.camera.last_test_ok)
        self.assertIsNotNone(self.camera.last_test_at)

        with patch(
            "platecam.views.fetch_snapshot",
            side_effect=SnapshotError("The camera did not answer."),
        ):
            self.client.post(url)
        self.camera.refresh_from_db()
        self.assertFalse(self.camera.last_test_ok)
        self.assertIn("did not answer", self.camera.last_test_message)

        with patch("platecam.views.fetch_snapshot", return_value=jpeg_bytes()), patch(
            "platecam.views.recognize_image", side_effect=OcrUnavailable("no model")
        ):
            self.client.post(url)
        self.camera.refresh_from_db()
        self.assertTrue(self.camera.last_test_ok)
        self.assertIn("OCR unavailable", self.camera.last_test_message)

        self.client.force_login(self.viewer)
        response = self.client.post(url)
        self.assertIn(response.status_code, (302, 403))

    def test_pairing_add_toggle_delete_and_validation(self):
        make_pairing(self.camera, self.terminal, "departure")
        other = make_terminal("VIEW-FID-2", company=self.company)
        self.client.force_login(self.manager)
        url = reverse("platecam-pairing-add", args=[self.camera.pk])
        self.client.post(
            url, {"terminal": other.pk, "event_kind": "arrival", "enabled": "on"}
        )
        pairing = CameraPairing.objects.get(camera=self.camera, terminal=other)
        self.assertEqual(pairing.company_id_id, self.company.pk)
        response = self.client.get(reverse("platecam-camera", args=[self.camera.pk]))
        self.assertContains(response, "VIEW-FID-2")

        response = self.client.post(
            url, {"terminal": other.pk, "event_kind": "arrival", "enabled": "on"}
        )
        self.assertEqual(
            CameraPairing.objects.filter(camera=self.camera, terminal=other).count(), 1
        )

        response = self.client.post(
            url,
            {
                "terminal": other.pk,
                "event_kind": "recognition",
                "window_start": "08:00",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Set both window times")

        self.client.post(reverse("platecam-pairing-toggle", args=[pairing.pk]))
        pairing.refresh_from_db()
        self.assertFalse(pairing.enabled)
        self.client.post(reverse("platecam-pairing-delete", args=[pairing.pk]))
        self.assertFalse(CameraPairing.objects.filter(pk=pairing.pk).exists())


class PermissionScopeTests(ViewBase):
    def test_writes_need_manage_and_post(self):
        self.client.force_login(self.viewer)
        before = PlateCamera.objects.count()
        response = self.client.post(
            reverse("platecam-camera-add"),
            {
                "name": "Nope",
                "mode": "http",
                "address": "http://cam/x",
                "company_id": self.company.pk,
                "enabled": "on",
            },
        )
        self.assertIn(response.status_code, (302, 403))
        self.assertEqual(PlateCamera.objects.count(), before)
        self.client.force_login(self.manager)
        self.assertEqual(
            self.client.get(reverse("platecam-camera-add")).status_code, 405
        )

    def test_company_scoping_hides_other_company_cameras(self):
        other = make_company("Other Views Ltd")
        hidden = make_camera("Hidden cam", other)
        self.client.force_login(self.manager)
        session = self.client.session
        session["selected_company"] = str(self.company.pk)
        session.save()
        response = self.client.get(reverse("platecam-cameras"))
        self.assertContains(response, "Gate cam")
        self.assertNotContains(response, hidden.name)
        response = self.client.get(reverse("platecam-camera", args=[hidden.pk]))
        self.assertEqual(response.status_code, 404)


class CameraAddressTests(ViewBase):
    """Credentials written into the address are never shown back (FR-017)."""

    def save_address(self, address, **extra):
        self.client.force_login(self.manager)
        data = {
            "name": "Gate cam",
            "mode": "rtsp",
            "address": address,
            "username": "",
            "password": "",
            "company_id": self.company.pk,
            "enabled": "on",
        }
        data.update(extra)
        self.client.post(reverse("platecam-camera-edit", args=[self.camera.pk]), data)
        self.camera.refresh_from_db()

    def test_credentials_move_out_of_the_address(self):
        self.save_address("rtsp://admin:p%40ss@cam.local:554/live?ch=1")
        self.assertEqual(
            (self.camera.address, self.camera.username, self.camera.password),
            ("rtsp://cam.local:554/live?ch=1", "admin", "p@ss"),
        )

    def test_secrets_in_the_query_are_masked_on_screen(self):
        PlateCamera.objects.filter(pk=self.camera.pk).update(
            address="http://cam.local/snap.cgi?user=admin&pwd=hush77&ch=1"
        )
        self.client.force_login(self.viewer)
        for url in (
            reverse("platecam-cameras"),
            reverse("platecam-camera", args=[self.camera.pk]),
        ):
            response = self.client.get(url)
            self.assertNotContains(response, "hush77")
            self.assertContains(response, "ch=1")

    def test_masked_address_can_be_saved_unchanged_and_is_masked_in_history(self):
        from auditlog.models import LogEntry

        secret = "http://cam.local/snap.cgi?user=admin&pwd=hush77"
        self.save_address(secret, mode="http")
        response = self.client.get(reverse("platecam-camera", args=[self.camera.pk]))
        self.assertNotContains(response, "hush77")
        self.save_address(self.camera.display_address, mode="http", name="Renamed")
        self.assertEqual((self.camera.name, self.camera.address), ("Renamed", secret))
        entries = LogEntry.objects.get_for_object(self.camera)
        self.assertTrue(entries.exists())
        for entry in entries:
            self.assertNotIn("hush77", f"{entry.changes}{entry.serialized_data}")


class ReadableStateTests(ViewBase):
    def detail(self, capture):
        self.client.force_login(self.viewer)
        return self.client.get(reverse("platecam-capture", args=[capture.pk]))

    def test_waiting_too_long_is_delayed(self):
        late = timezone.now() - timedelta(minutes=10)
        capture = self.capture(state="queued")
        self.assertNotContains(self.detail(capture), "Delayed")
        PlateCapture.objects.filter(pk=capture.pk).update(created_at=late)
        self.assertContains(self.detail(capture), "Delayed")
        self.assertContains(self.client.get(reverse("platecam-captures")), "Delayed")
        PlateCapture.objects.filter(pk=capture.pk).update(state="saved")
        self.assertNotContains(self.detail(capture), "Delayed")

    def test_low_confidence_is_not_called_unknown(self):
        capture = self.capture(
            state="saved",
            plate="30A-1",
            plate_key="30A1",
            review="check",
            review_reasons=["low"],
        )
        response = self.detail(capture)
        self.assertContains(response, "Needs checking — not matched")
        self.assertNotContains(response, "Unknown plate")
        response = self.client.get(reverse("platecam-captures"), {"match": "unknown"})
        self.assertNotContains(response, "30A-1<")

    def test_owner_state_and_event_name(self):
        vehicle = make_vehicle(self.company, "30A-1", self.employee)
        capture = self.capture(
            state="saved", plate="30A-1", plate_key="30A1", vehicle=vehicle
        )
        response = self.detail(capture)
        self.assertContains(response, "<td>Arrival</td>")
        self.assertNotContains(response, "Inactive employee")
        type(self.employee).objects.filter(pk=self.employee.pk).update(is_active=False)
        self.assertContains(self.detail(capture), "Inactive employee")
        PlateVehicle.objects.filter(pk=vehicle.pk).update(employee=None)
        self.assertContains(self.detail(capture), "No owner")


class TerminalPageTests(ViewBase):
    """The pairing is also listed from the FaceID terminal's side (US1)."""

    def setUp(self):
        super().setUp()
        make_pairing(self.camera, self.terminal, "arrival")
        self.user = make_role_user(
            "termadmin",
            self.company,
            ("biometric", "view_biometricdevices"),
            ("biometric", "manage_access_control"),
        )
        self.url = reverse("ebkn-terminal-employees", args=[self.terminal.device_id])

    def test_paired_cameras_are_listed(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, "Plate cameras")
        self.assertContains(response, "Gate cam")
        self.assertContains(response, reverse("platecam-camera", args=[self.camera.pk]))

    def test_nothing_is_shown_when_the_module_is_off(self):
        self.client.force_login(self.user)
        with patch("base.templatetags.horillafilters.apps.is_installed") as installed:
            installed.side_effect = lambda name: name != "platecam"
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Gate cam")
