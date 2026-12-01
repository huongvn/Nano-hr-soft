"""
Prepare an attendance face photo for a terminal (research R6, FR-017).

The terminal takes a JPEG of at most 32 KB. The photo is turned upright from
its EXIF orientation, centre-cropped to a 3:4 portrait, scaled to at most
480 px tall, and saved at decreasing JPEG quality until it fits.
"""

import hashlib
import io

from django.utils.translation import gettext as _
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 32 * 1024
MAX_HEIGHT = 480
MIN_SIDE = 80
QUALITIES = (90, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40, 35, 30)


class FaceImageError(ValueError):
    """The photo cannot be used as a face for the terminal."""


def _portrait(image):
    width, height = image.size
    target = 3 / 4
    if width / height > target:  # too wide: trim the sides
        new_width = int(height * target)
        left = (width - new_width) // 2
        return image.crop((left, 0, left + new_width, height))
    new_height = int(width / target)  # too tall: trim top and bottom equally
    top = (height - new_height) // 2
    return image.crop((0, top, width, top + new_height))


def prepare(source):
    """
    ``source`` is bytes or a readable file. Returns JPEG bytes <= 32 KB, or
    raises FaceImageError with a reason fit to show an HR user.
    """
    data = source if isinstance(source, bytes) else source.read()
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise FaceImageError(_("The file is not a readable image.")) from error

    image = ImageOps.exif_transpose(image)
    if min(image.size) < MIN_SIDE:
        raise FaceImageError(
            _("The photo is too small (at least %(px)s px on each side).")
            % {"px": MIN_SIDE}
        )
    image = _portrait(image.convert("RGB"))
    if image.height > MAX_HEIGHT:
        image = image.resize(
            (int(image.width * MAX_HEIGHT / image.height), MAX_HEIGHT),
            Image.Resampling.LANCZOS,
        )

    while True:
        for quality in QUALITIES:
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=quality, optimize=True)
            if buffer.tell() <= MAX_BYTES:
                return buffer.getvalue()
        if image.height <= 240:
            raise FaceImageError(_("The photo cannot be made small enough."))
        image = image.resize(
            (image.width * 3 // 4, image.height * 3 // 4), Image.Resampling.LANCZOS
        )


def digest(data):
    return hashlib.sha256(data).hexdigest()
