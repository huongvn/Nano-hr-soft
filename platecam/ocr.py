"""
License-plate reading with the ONNX ALPR stack (specs/006-plate-cameras, R5).

``recognize_image`` is the module's one seam: the worker calls it on the saved
snapshot and gets an ``OcrReading``. The ONNX packages are imported only here, on
first use, so the rest of the app runs without them installed and tests stub the
function.
"""

import io
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

from platecam.plates import clean_plate

logger = logging.getLogger(__name__)

# The best generic pair on Vietnamese plates (live-check.md, T035).
DEFAULT_DETECTOR = "yolo-v9-t-512-license-plate-end2end"
DEFAULT_MODEL = "cct-s-v2-global-model"

PLATE_LABELS = ["License Plate"]
# The platecam_models volume: fine-tuned files, never in the source tree (FR-022).
MODEL_DIR = Path(settings.BASE_DIR) / "models" / "platecam"

# Library models offered in the settings screen; downloaded on first use.
LIBRARY_DETECTORS = [
    "yolo-v9-t-384-license-plate-end2end",
    "yolo-v9-t-512-license-plate-end2end",
    "yolo-v9-t-640-license-plate-end2end",
    "yolo-v9-s-608-license-plate-end2end",
]
LIBRARY_MODELS = ["cct-xs-v2-global-model", "cct-s-v2-global-model"]

# Holds the one engine in use, by its configuration.
_ALPR_CACHE = {}


class OcrUnavailable(Exception):
    """The OCR engine or its model is not available."""


@dataclass
class OcrReading:
    text: str = ""
    confidence: float = 0.0
    box: tuple = None  # (x1, y1, x2, y2) in image pixels
    several: bool = False
    model_version: str = ""
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True)
class OcrConfig:
    detector: str
    model: str
    version: str
    detection_confidence: float
    min_confidence: float
    threads: int

    @property
    def engine_key(self):
        """What the loaded engine depends on; the rest applies to its results."""
        return (self.detector, self.model, self.detection_confidence, self.threads)


def default_names():
    """The (detector, model) used when nothing is chosen on the settings screen."""
    return (
        getattr(settings, "HORILLA_PLATE_OCR_DETECTOR", "") or DEFAULT_DETECTOR,
        getattr(settings, "HORILLA_PLATE_OCR_MODEL", "") or DEFAULT_MODEL,
    )


def build_config(row):
    """The configuration of a ``PlateOcrSettings`` row, saved or not."""
    default_detector, default_model = default_names()
    model = row.ocr_model or default_model
    version = model
    if model == default_model:
        version = getattr(settings, "HORILLA_PLATE_OCR_VERSION", "") or model
    return OcrConfig(
        detector=row.detector or default_detector,
        model=model,
        version=version,
        detection_confidence=row.detection_confidence / 100,
        min_confidence=row.min_confidence / 100,
        # More threads than CPUs only makes them wait for each other.
        threads=max(1, min(row.threads, os.cpu_count() or 1)),
    )


def current_config():
    """Saved settings over the environment's; read for every photo (FR-024)."""
    from platecam.models import PlateOcrSettings

    return build_config(PlateOcrSettings.load())


def model_version():
    return current_config().version


def volume_files():
    """(detector files, OCR model files) in the model volume; only OCR has a .yaml."""
    detectors, models = [], []
    for path in sorted(MODEL_DIR.glob("*.onnx")):
        found = models if path.with_suffix(".yaml").is_file() else detectors
        found.append(path.name)
    return detectors, models


def _model_file(name):
    """The file behind a ``*.onnx`` setting (relative names: the model volume)."""
    path = MODEL_DIR / name  # an absolute name replaces MODEL_DIR
    if not path.is_file():
        raise OcrUnavailable(f"The model file {name} was not found.")
    return path


def _session_options(threads):
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    return options


def _model_options(config):
    """
    ``ALPR`` arguments for library model names or fine-tuned ONNX files. An OCR file
    needs its fast-plate-ocr config beside it: ``name.onnx`` + ``name.yaml``.
    """
    detector, model = config.detector, config.model
    session = _session_options(config.threads)
    options = {
        "detector_conf_thresh": config.detection_confidence,
        "detector_sess_options": session,
        "ocr_sess_options": session,
    }
    if detector.lower().endswith(".onnx"):
        path = _model_file(detector)
        from open_image_models.detection.core.yolo_v9 import YoloV9Detector

        options["detector"] = YoloV9Detector(
            str(path),
            class_labels=PLATE_LABELS,
            conf_thresh=config.detection_confidence,
            sess_options=session,
        )
    else:
        options["detector_model"] = detector
    if model.lower().endswith(".onnx"):
        path = _model_file(model)
        config = path.with_suffix(".yaml")
        if not config.is_file():
            raise OcrUnavailable(
                f"The model config {config.name} was not found beside {path.name}."
            )
        options["ocr_model"] = None
        options["ocr_model_path"] = str(path)
        options["ocr_config_path"] = str(config)
    else:
        options["ocr_model"] = model
    return options


def _alpr(config):
    instance = _ALPR_CACHE.get(config.engine_key)
    if instance is not None:
        return instance
    try:
        from fast_alpr import ALPR
    except ImportError as error:
        raise OcrUnavailable("The OCR engine is not installed.") from error
    try:
        instance = ALPR(**_model_options(config))
    except OcrUnavailable:
        raise
    except Exception as error:
        raise OcrUnavailable(f"The OCR model is not available: {error}") from error
    _ALPR_CACHE.clear()
    _ALPR_CACHE[config.engine_key] = instance
    return instance


def check_config(config):
    """Load the models of ``config`` and run them once; ``OcrUnavailable`` if not."""
    import numpy as np

    alpr = _alpr(config)
    try:
        alpr.predict(np.zeros((320, 320, 3), dtype="uint8"))
    except Exception as error:
        _ALPR_CACHE.pop(config.engine_key, None)
        raise OcrUnavailable(f"The OCR engine failed: {error}") from error


def _as_bgr(raw):
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(raw)) as image:
        rgb = np.array(image.convert("RGB"))
    return rgb[:, :, ::-1].copy()  # fast-alpr expects OpenCV's BGR order


def _confidence(value):
    """
    fast-alpr gives one number, or one per character. The weakest one counts: a
    plate with a single wrong character is a wrong plate, and a mean hides it.
    """
    values = value if isinstance(value, (list, tuple)) else [value]
    numbers = [float(number) for number in values if number is not None]
    if not numbers:
        return 0.0
    return max(0.0, min(1.0, min(numbers)))


def _box_of(result, width, height):
    """The plate's (x1, y1, x2, y2) clipped to the image, or None when empty."""
    box = result.detection.bounding_box
    x1, x2 = (int(max(0, min(width, x))) for x in (box.x1, box.x2))
    y1, y2 = (int(max(0, min(height, y))) for y in (box.y1, box.y2))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    return (x1, y1, x2, y2)


def recognize_image(source):
    """
    Read the plate from an image path or bytes. Raises ``OcrUnavailable`` when
    the engine/model cannot run; empty text means "no plate read".
    """
    try:
        if isinstance(source, (bytes, bytearray)):
            raw = bytes(source)
        else:
            with open(source, "rb") as handle:
                raw = handle.read()
        array = _as_bgr(raw)
    except Exception as error:
        raise ValueError(f"The photo could not be read: {error}") from error
    config = current_config()
    alpr = _alpr(config)
    height, width = array.shape[:2]
    try:
        results = alpr.predict(array) or []
    except Exception as error:
        raise OcrUnavailable(f"The OCR engine failed: {error}") from error
    candidates = []
    for result in results:
        text = clean_plate(result.ocr.text) if result.ocr else ""
        if not text:
            continue
        candidates.append(
            (_confidence(result.ocr.confidence), text, _box_of(result, width, height))
        )
    raw_summary = {"candidates": len(candidates)}
    if not candidates:
        return OcrReading(model_version=config.version, raw=raw_summary)
    confidence, text, box = max(candidates, key=lambda item: item[0])
    return OcrReading(
        text=text,
        confidence=confidence,
        box=box,
        several=len(candidates) > 1,
        model_version=config.version,
        raw=raw_summary,
    )
