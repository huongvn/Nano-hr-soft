"""
License-plate reading with the ONNX ALPR stack (specs/006-plate-cameras, R5).

``recognize_image`` is the module's one seam: the worker calls it on the saved
snapshot and gets an ``OcrReading``. The ONNX packages are imported only here, on
first use, so the rest of the app runs without them installed and tests stub the
function.
"""

import io
import logging
from dataclasses import dataclass, field

from django.conf import settings

from platecam.plates import clean_plate

logger = logging.getLogger(__name__)

DEFAULT_DETECTOR = "yolo-v9-t-384-license-plate-end2end"
DEFAULT_MODEL = "cct-xs-v2-global-model"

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


def model_version():
    version = getattr(settings, "HORILLA_PLATE_OCR_VERSION", "")
    model = getattr(settings, "HORILLA_PLATE_OCR_MODEL", "")
    return version or model or DEFAULT_MODEL


def _alpr():
    detector = getattr(settings, "HORILLA_PLATE_OCR_DETECTOR", "") or DEFAULT_DETECTOR
    model = getattr(settings, "HORILLA_PLATE_OCR_MODEL", "") or DEFAULT_MODEL
    key = (detector, model)
    if key in _ALPR_CACHE:
        return _ALPR_CACHE[key]
    try:
        from fast_alpr import ALPR
    except ImportError as error:
        raise OcrUnavailable("The OCR engine is not installed.") from error
    try:
        instance = ALPR(detector_model=detector, ocr_model=model)
    except Exception as error:
        raise OcrUnavailable(f"The OCR model is not available: {error}") from error
    _ALPR_CACHE[key] = instance
    return instance


def _as_bgr(raw):
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(raw)) as image:
        rgb = np.array(image.convert("RGB"))
    return rgb[:, :, ::-1].copy()  # fast-alpr expects OpenCV's BGR order


def _to_float(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number > 1.0:
        number /= 100.0
    return max(0.0, min(1.0, number))


def _box_of(result, width, height):
    """Best-effort bounding box from a fast-alpr result, clipped to the image."""
    box = getattr(result, "bbox", None)
    if box is None:
        detection = getattr(result, "detection", None)
        if detection is not None:
            box = getattr(detection, "bbox", None) or getattr(detection, "box", None)
            if box is None and isinstance(detection, dict):
                box = detection.get("bbox") or detection.get("box")
    if isinstance(result, dict):
        box = box or result.get("bbox")
    if box is None:
        return None
    try:
        values = list(box)
        if len(values) != 4:
            return None
        x1, y1, x2, y2 = (float(v) for v in values)
    except (TypeError, ValueError):
        return None
    x1, x2 = sorted((max(0.0, min(float(width), x1)), max(0.0, min(float(width), x2))))
    y1, y2 = sorted(
        (max(0.0, min(float(height), y1)), max(0.0, min(float(height), y2)))
    )
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    return (int(x1), int(y1), int(x2), int(y2))


def _text_confidence(result):
    ocr = getattr(result, "ocr", None)
    if ocr is None and isinstance(result, dict):
        ocr = result.get("ocr")
    if ocr is None:
        return "", 0.0
    if isinstance(ocr, dict):
        text = ocr.get("text") or ""
        confidence = ocr.get("confidence")
    else:
        text = getattr(ocr, "text", "") or ""
        confidence = getattr(ocr, "confidence", None)
    return str(text), _to_float(confidence)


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
    alpr = _alpr()
    height, width = array.shape[:2]
    try:
        results = alpr.predict(array) or []
    except Exception as error:
        raise OcrUnavailable(f"The OCR engine failed: {error}") from error
    if not isinstance(results, (list, tuple)):
        results = [results]
    candidates = []
    for result in results:
        text, confidence = _text_confidence(result)
        text = clean_plate(text)
        if not text:
            continue
        candidates.append(
            (
                confidence,
                text,
                _box_of(result, width, height),
            )
        )
    raw_summary = {"candidates": len(candidates)}
    if not candidates:
        return OcrReading(model_version=model_version(), raw=raw_summary)
    confidence, text, box = max(candidates, key=lambda item: item[0])
    return OcrReading(
        text=text,
        confidence=confidence,
        box=box,
        several=len(candidates) > 1,
        model_version=model_version(),
        raw=raw_summary,
    )
