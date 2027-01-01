"""ONNX ALPR adapter (T009): fake fast_alpr module, confidence, model version."""

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings

from platecam import ocr
from platecam.ocr import OcrUnavailable, recognize_image

from .fixtures import jpeg_bytes


def fake_fast_alpr(results=None, fail_init=False, fail_predict=False):
    module = SimpleNamespace()

    class FakeALPR:
        def __init__(self, **options):
            if fail_init:
                raise RuntimeError("model file missing")
            module.options = options

        def predict(self, image):
            if fail_predict:
                raise RuntimeError("inference crashed")
            return results or []

    module.ALPR = FakeALPR
    return module


# The same shapes as fast-alpr 0.4.0 / open-image-models 0.6.0: a frozen box that
# is not iterable, and one confidence per character slot.
@dataclass(frozen=True)
class BoundingBox:
    x1: int
    y1: int
    x2: int
    y2: int


def plate_result(text, confidence, bbox=(10, 20, 110, 50)):
    if not isinstance(confidence, list):
        confidence = [confidence] * 10
    return SimpleNamespace(
        detection=SimpleNamespace(
            label="License Plate", confidence=0.84, bounding_box=BoundingBox(*bbox)
        ),
        ocr=SimpleNamespace(text=text, confidence=confidence, region=None),
    )


# Whatever this install sets in .env must not change these tests.
@override_settings(
    HORILLA_PLATE_OCR_DETECTOR="",
    HORILLA_PLATE_OCR_MODEL="",
    HORILLA_PLATE_OCR_VERSION="",
)
class OcrAdapterTests(TestCase):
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

    def test_confidence_is_that_of_the_weakest_character(self):
        results = [plate_result("30A12345", [1.0, 0.8, 0.6])]
        with patch.dict(sys.modules, {"fast_alpr": fake_fast_alpr(results=results)}):
            reading = recognize_image(jpeg_bytes())
        self.assertAlmostEqual(reading.confidence, 0.6)
        self.assertEqual(reading.box, (10, 20, 110, 50))

    def test_plate_without_ocr_result_is_not_a_reading(self):
        result = plate_result("X", 0.9)
        result.ocr = None
        with patch.dict(sys.modules, {"fast_alpr": fake_fast_alpr(results=[result])}):
            self.assertEqual(recognize_image(jpeg_bytes()).text, "")


class CustomModelTests(TestCase):
    """Fine-tuned model files from the model volume (FR-022)."""

    def setUp(self):
        ocr._ALPR_CACHE.clear()
        self.addCleanup(ocr._ALPR_CACHE.clear)
        folder = tempfile.TemporaryDirectory(prefix="platecam-models-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patcher = patch.object(ocr, "MODEL_DIR", self.folder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self):
        module = fake_fast_alpr(results=[plate_result("30A12345", 0.9)])
        yolo = SimpleNamespace(
            YoloV9Detector=lambda path, class_labels, **kw: ("detector", path)
        )
        fakes = {
            "fast_alpr": module,
            "open_image_models.detection.core.yolo_v9": yolo,
        }
        with patch.dict(sys.modules, fakes):
            reading = recognize_image(jpeg_bytes())
        return reading, module.options

    @override_settings(
        HORILLA_PLATE_OCR_DETECTOR="vn-det.onnx",
        HORILLA_PLATE_OCR_MODEL="vn-ocr.onnx",
        HORILLA_PLATE_OCR_VERSION="",
    )
    def test_files_in_the_volume_are_loaded(self):
        for name in ("vn-det.onnx", "vn-ocr.onnx", "vn-ocr.yaml"):
            (self.folder / name).write_bytes(b"x")
        reading, options = self.read()
        self.assertEqual(
            options["detector"], ("detector", str(self.folder / "vn-det.onnx"))
        )
        self.assertEqual(options["ocr_model_path"], str(self.folder / "vn-ocr.onnx"))
        self.assertEqual(options["ocr_config_path"], str(self.folder / "vn-ocr.yaml"))
        self.assertIsNone(options["ocr_model"])
        self.assertEqual(reading.model_version, "vn-ocr.onnx")

    @override_settings(
        HORILLA_PLATE_OCR_DETECTOR="", HORILLA_PLATE_OCR_MODEL="vn-ocr.onnx"
    )
    def test_missing_file_or_config_leaves_one_way_of_reading(self):
        reading, options = self.read()
        self.assertIn("vn-ocr.onnx was not found", reading.missing)
        self.assertEqual(options["ocr_model"], ocr.DEFAULT_SECOND_MODEL)
        self.assertEqual(
            [way.model_version for way in reading.ways], [ocr.DEFAULT_SECOND_MODEL]
        )
        (self.folder / "vn-ocr.onnx").write_bytes(b"x")
        ocr._ALPR_CACHE.clear()
        self.assertIn("vn-ocr.yaml", self.read()[0].missing)


@override_settings(
    HORILLA_PLATE_OCR_DETECTOR="",
    HORILLA_PLATE_OCR_MODEL="",
    HORILLA_PLATE_OCR_VERSION="",
    HORILLA_PLATE_OCR_SECOND_MODEL="",
)
class SecondModelTests(TestCase):
    """Both models read the crop the detector cut out (008, FR-001, FR-004)."""

    def setUp(self):
        ocr._ALPR_CACHE.clear()
        self.addCleanup(ocr._ALPR_CACHE.clear)

    def engine(self, first, second):
        """fast_alpr whose ALPR passes one crop to its ``ocr``, like the real one."""
        crops = []

        def reader(answer):
            def predict(crop):
                crops.append(crop)
                if isinstance(answer, Exception):
                    raise answer
                return SimpleNamespace(text=answer, confidence=[0.9, 0.8])

            return SimpleNamespace(predict=predict)

        class FakeALPR:
            def __init__(self, **options):
                self.ocr = reader(first)

            def predict(self, image):
                box = plate_result("", 0).detection
                return [SimpleNamespace(detection=box, ocr=self.ocr.predict("crop"))]

        def load(**options):
            if second is None:
                raise RuntimeError("no internet")
            return reader(second)

        modules = {
            "fast_alpr": SimpleNamespace(ALPR=FakeALPR),
            "fast_alpr.default_ocr": SimpleNamespace(DefaultOCR=load),
        }
        with patch.dict(sys.modules, modules):
            return recognize_image(jpeg_bytes()), crops

    def test_both_read_the_same_crop(self):
        reading, crops = self.engine("30A12345", "30A12346")
        self.assertEqual(crops, ["crop", "crop"])
        self.assertEqual(
            [(way.text, way.model_version) for way in reading.ways],
            [("30A12345", ocr.DEFAULT_MODEL), ("30A12346", ocr.DEFAULT_SECOND_MODEL)],
        )
        self.assertEqual(reading.missing, "")

    def test_one_that_cannot_be_loaded_or_fails_leaves_the_other(self):
        for first, second, text, why in (
            ("30A12345", None, "30A12345", "no internet"),
            ("30A12345", RuntimeError("crash"), "30A12345", "crash"),
            (RuntimeError("crash"), "30A12345", "30A12345", "crash"),
        ):
            with self.subTest(first=first, second=second):
                ocr._ALPR_CACHE.clear()
                reading, _crops = self.engine(first, second)
                self.assertEqual((reading.text, len(reading.ways)), (text, 1))
                self.assertIn(why, reading.missing)

    def test_a_missing_model_is_tried_again_later(self):
        self.engine("30A12345", None)
        self.assertEqual(len(self.engine("30A12345", "30A12345")[0].ways), 1)
        with patch.object(ocr, "RETRY_SECONDS", -1):
            reading, _crops = self.engine("30A12345", "30A12345")
        self.assertEqual(len(reading.ways), 2)

    @override_settings(HORILLA_PLATE_OCR_SECOND_MODEL="cct-s-v2-global-model.onnx")
    def test_the_same_model_twice_counts_once(self):
        reading, _crops = self.engine("30A12345", "30A12345")
        self.assertEqual(len(reading.ways), 1)
        self.assertIn("same model", reading.missing)
