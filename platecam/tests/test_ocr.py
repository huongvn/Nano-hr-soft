"""ONNX ALPR adapter (T009): fake fast_alpr module, confidence, model version."""

import sys
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from platecam import ocr
from platecam.ocr import OcrUnavailable, recognize_image

from .fixtures import jpeg_bytes


def fake_fast_alpr(results=None, fail_init=False, fail_predict=False):
    module = SimpleNamespace()

    class FakeALPR:
        def __init__(self, detector_model, ocr_model):
            if fail_init:
                raise RuntimeError("model file missing")
            self.detector_model = detector_model
            self.ocr_model = ocr_model

        def predict(self, image):
            if fail_predict:
                raise RuntimeError("inference crashed")
            return results or []

    module.ALPR = FakeALPR
    return module


def plate_result(text, confidence, bbox=(10, 20, 110, 50)):
    return SimpleNamespace(
        ocr=SimpleNamespace(text=text, confidence=confidence),
        bbox=bbox,
    )


class OcrAdapterTests(SimpleTestCase):
    def setUp(self):
        ocr._ALPR_CACHE.clear()

    def tearDown(self):
        ocr._ALPR_CACHE.clear()

    @override_settings(
        HORILLA_PLATE_OCR_DETECTOR="det-vn",
        HORILLA_PLATE_OCR_MODEL="ocr-vn",
        HORILLA_PLATE_OCR_VERSION="vn-2026.1",
    )
    def test_picks_the_best_reading_and_reports_several(self):
        results = [
            plate_result("30A-123.45", 0.72, bbox=(10, 20, 110, 50)),
            plate_result("51c-999.99", 0.91, bbox=(-5, 5, 500, 500)),
        ]
        with patch.dict(sys.modules, {"fast_alpr": fake_fast_alpr(results=results)}):
            reading = recognize_image(jpeg_bytes(size=(160, 120)))
        self.assertEqual(reading.text, "51C-999.99")
        self.assertAlmostEqual(reading.confidence, 0.91)
        self.assertTrue(reading.several)
        self.assertEqual(reading.model_version, "vn-2026.1")
        self.assertEqual(reading.box, (0, 5, 160, 120))

    @override_settings(
        HORILLA_PLATE_OCR_DETECTOR="",
        HORILLA_PLATE_OCR_MODEL="",
        HORILLA_PLATE_OCR_VERSION="",
    )
    def test_no_plate_returns_empty_reading(self):
        with patch.dict(sys.modules, {"fast_alpr": fake_fast_alpr(results=[])}):
            reading = recognize_image(jpeg_bytes())
        self.assertEqual(reading.text, "")
        self.assertFalse(reading.several)
        self.assertEqual(reading.model_version, ocr.DEFAULT_MODEL)

    def test_missing_package_is_unavailable(self):
        with patch.dict(sys.modules, {"fast_alpr": None}):
            with self.assertRaisesMessage(OcrUnavailable, "not installed"):
                recognize_image(jpeg_bytes())

    def test_model_failure_is_unavailable(self):
        with patch.dict(sys.modules, {"fast_alpr": fake_fast_alpr(fail_init=True)}):
            with self.assertRaisesMessage(OcrUnavailable, "model is not available"):
                recognize_image(jpeg_bytes())

    def test_inference_failure_is_unavailable(self):
        with patch.dict(sys.modules, {"fast_alpr": fake_fast_alpr(fail_predict=True)}):
            with self.assertRaisesMessage(OcrUnavailable, "engine failed"):
                recognize_image(jpeg_bytes())

    def test_percent_confidence_is_scaled(self):
        results = [plate_result("30A-123.45", 87)]
        with patch.dict(sys.modules, {"fast_alpr": fake_fast_alpr(results=results)}):
            reading = recognize_image(jpeg_bytes())
        self.assertAlmostEqual(reading.confidence, 0.87)
