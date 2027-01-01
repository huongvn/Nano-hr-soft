"""OCR settings on the Cameras screen (US6, FR-024; T039–T041)."""

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from auditlog.models import LogEntry
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from horilla.testkit.factories import make_company
from platecam import ocr, worker
from platecam.models import PlateCapture, PlateOcrSettings, PlateReading
from platecam.ocr import OcrUnavailable, recognize_image

from .fixtures import (
    MANAGE_PERM,
    VIEW_PERM,
    jpeg_bytes,
    make_role_user,
    ocr_reading,
    temp_media,
)
from .test_ocr import fake_fast_alpr, plate_result
from .test_views import ViewBase

ENV = {
    "HORILLA_PLATE_OCR_DETECTOR": "env-det",
    "HORILLA_PLATE_OCR_MODEL": "env-ocr",
    "HORILLA_PLATE_OCR_VERSION": "env-version",
    "HORILLA_PLATE_OCR_MIN_CONFIDENCE": 0.6,
}


def save_settings(**values):
    row = PlateOcrSettings.load()
    for name, value in values.items():
        setattr(row, name, value)
    row.save()
    return row


@override_settings(**ENV)
class CurrentConfigTests(TestCase):
    def setUp(self):
        ocr._ALPR_CACHE.clear()
        self.addCleanup(ocr._ALPR_CACHE.clear)

    def test_environment_applies_until_something_is_saved(self):
        config = ocr.current_config()
        self.assertEqual((config.detector, config.model), ("env-det", "env-ocr"))
        self.assertEqual(config.version, "env-version")
        self.assertAlmostEqual(config.min_confidence, 0.6)
        self.assertAlmostEqual(config.detection_confidence, 0.4)
        self.assertEqual(config.threads, 4)

    def test_saved_values_win_and_name_their_own_version(self):
        save_settings(ocr_model="other-ocr", min_confidence=85, threads=2)
        config = ocr.current_config()
        self.assertEqual((config.detector, config.model), ("env-det", "other-ocr"))
        self.assertEqual(config.version, "other-ocr")
        self.assertAlmostEqual(config.min_confidence, 0.85)
        self.assertEqual(config.threads, 2)

    def test_there_is_only_one_row(self):
        save_settings(threads=2)
        PlateOcrSettings(threads=3).save()
        self.assertEqual(PlateOcrSettings.objects.count(), 1)
        self.assertEqual(PlateOcrSettings.load().threads, 3)

    def test_engine_gets_the_settings_and_is_replaced_on_change(self):
        module = fake_fast_alpr(results=[plate_result("30A12345", 0.9)])
        with (
            patch.dict(sys.modules, {"fast_alpr": module}),
            patch("platecam.ocr.os.cpu_count", return_value=8),
        ):
            save_settings(detection_confidence=25, threads=3)
            recognize_image(jpeg_bytes())
            first = module.options
            self.assertAlmostEqual(first["detector_conf_thresh"], 0.25)
            for name in ("detector_sess_options", "ocr_sess_options"):
                self.assertEqual(first[name].intra_op_num_threads, 3)
            recognize_image(jpeg_bytes())
            self.assertIs(module.options, first)  # still loaded, not built again
            save_settings(threads=2)
            recognize_image(jpeg_bytes())
        self.assertEqual(
            module.options["detector_sess_options"].intra_op_num_threads, 2
        )
        self.assertEqual(len(ocr._ALPR_CACHE), 1)

    def test_threads_never_exceed_the_cpus(self):
        save_settings(threads=16)
        with patch("platecam.ocr.os.cpu_count", return_value=2):
            self.assertEqual(ocr.current_config().threads, 2)


class WorkerThresholdTests(ViewBase):
    def test_saved_limit_flags_the_next_reading_only(self):
        old = self.capture("1", state="saved", plate="30A1", review="accepted")
        save_settings(min_confidence=95)
        new = self.capture("2", state="ocr_queued", image="platecam/captures/x.jpg")
        reading = ocr_reading(model_version="m")
        with patch("platecam.worker.recognize_image", return_value=reading):
            worker.run_ocr_once()
        new.refresh_from_db()
        old.refresh_from_db()
        self.assertEqual(new.state, PlateCapture.SAVED)
        self.assertEqual((new.review, new.review_reasons), ("check", ["low"]))
        self.assertEqual(old.review, "accepted")


@override_settings(**ENV)
class OcrSettingsScreenTests(TestCase):
    def setUp(self):
        temp_media(self)
        company = make_company("OCR Ltd")
        self.manager = make_role_user("ocrmgr", company, VIEW_PERM, MANAGE_PERM)
        self.viewer = make_role_user("ocrview", company, VIEW_PERM)
        self.url = reverse("platecam-ocr-settings")
        folder = tempfile.TemporaryDirectory(prefix="platecam-models-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name in ("gate-det.onnx", "gate-ocr.onnx", "gate-ocr.yaml"):
            (self.folder / name).write_bytes(b"x")
        patcher = patch.object(ocr, "MODEL_DIR", self.folder)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client.force_login(self.manager)

    def post(self, **changes):
        data = {
            "detector": "",
            "ocr_model": "",
            "second_model": "",
            "photos": 3,
            "detection_confidence": 40,
            "min_confidence": 60,
            "threads": 4,
            **changes,
        }
        return self.client.post(self.url, data)

    def test_page_shows_values_in_use_and_files_in_the_right_list(self):
        with override_settings(HORILLA_PLATE_OCR_MIN_CONFIDENCE=0.6):
            response = self.client.get(self.url)
        form = response.context["form"]
        self.assertEqual(form["min_confidence"].value(), 60)

        def names(field):
            return str(form[field])

        self.assertIn("gate-det.onnx", names("detector"))
        self.assertNotIn("gate-ocr.onnx", names("detector"))
        self.assertIn("gate-ocr.onnx", names("ocr_model"))
        self.assertNotIn("gate-det.onnx", names("ocr_model"))
        self.assertIn("env-ocr", names("ocr_model"))
        self.assertNotContains(response, "Horilla")

    def test_save_checks_the_model_and_records_history(self):
        with patch("platecam.forms.check_config", return_value="") as check:
            response = self.post(ocr_model="gate-ocr.onnx", min_confidence=80)
        self.assertRedirects(response, self.url)
        self.assertEqual(check.call_args.args[0].model, "gate-ocr.onnx")
        row = PlateOcrSettings.objects.get()
        self.assertEqual((row.ocr_model, row.min_confidence), ("gate-ocr.onnx", 80))
        self.assertTrue(LogEntry.objects.get_for_object(row).exists())

    def test_model_that_does_not_load_is_refused(self):
        with patch(
            "platecam.forms.check_config", side_effect=OcrUnavailable("bad file")
        ):
            response = self.post(ocr_model="gate-ocr.onnx")
        self.assertContains(response, "bad file")
        self.assertFalse(PlateOcrSettings.objects.exists())

    def test_limits_can_be_saved_while_the_engine_is_broken(self):
        with patch("platecam.forms.check_config", side_effect=OcrUnavailable("x")):
            self.assertRedirects(self.post(min_confidence=75), self.url)

    def test_bad_values_and_unlisted_files_are_refused(self):
        for changes in (
            {"min_confidence": 101},
            {"detection_confidence": 0},
            {"threads": 0},
            {"photos": 0},
            {"photos": 6},
            {"ocr_model": "../../etc/passwd.onnx"},
            {"detector": "unknown-model"},
        ):
            with self.subTest(changes), patch(
                "platecam.forms.check_config", return_value=""
            ):
                self.assertEqual(self.post(**changes).status_code, 200)
        self.assertFalse(PlateOcrSettings.objects.exists())

    def test_the_same_model_twice_is_refused(self):
        with patch("platecam.forms.check_config", return_value=""):
            for changes in (
                {"second_model": "gate-ocr.onnx", "ocr_model": "gate-ocr.onnx"},
                {"second_model": "cct-s-v2-global-model"}
                | {"ocr_model": "cct-s-v2-global-model"},
            ):
                response = self.post(**changes)
                self.assertContains(response, "Choose two different models")
        self.assertFalse(PlateOcrSettings.objects.exists())

    def test_a_second_model_that_does_not_load_is_refused(self):
        with patch("platecam.forms.check_config", return_value="no such file"):
            response = self.post(second_model="gate-ocr.onnx")
        self.assertContains(response, "no such file")
        self.assertFalse(PlateOcrSettings.objects.exists())

    def test_page_warns_while_plates_are_read_in_one_way(self):
        self.assertNotContains(self.client.get(self.url), "read by one model only")
        capture = PlateCapture.objects.create(event_at=timezone.now())
        PlateReading.objects.create(
            capture=capture, kind="ocr", photo_number=1, raw={"missing": "file x gone"}
        )
        response = self.client.get(self.url)
        self.assertContains(response, "read by one model only")
        self.assertContains(response, "file x gone")

    def test_missing_saved_file_is_marked_and_page_opens(self):
        save_settings(ocr_model="gone.onnx")
        self.assertContains(self.client.get(self.url), "gone.onnx (file missing)")

    def test_viewer_is_refused_and_sees_no_button(self):
        cameras = reverse("platecam-cameras")
        self.assertContains(self.client.get(cameras), self.url)
        self.client.force_login(self.viewer)
        self.assertNotContains(self.client.get(cameras), self.url)
        self.assertNotIn("form", self.client.get(self.url).context or {})
        self.post(min_confidence=99)
        self.assertFalse(PlateOcrSettings.objects.exists())
