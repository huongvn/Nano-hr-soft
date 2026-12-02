"""Face photo preparation for EBKN terminals (specs/002-ebkn-faceid, T024)."""

import io
import random

from django.test import SimpleTestCase
from PIL import Image

from biometric.ebkn import faces


def noisy(width, height, fmt="PNG", exif_orientation=None):
    """A hard-to-compress image, so the size limit is really exercised."""
    rng = random.Random(7)
    image = Image.new("RGB", (width, height))
    image.putdata(
        [
            (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(width * height)
        ]
    )
    buffer = io.BytesIO()
    kwargs = {}
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kwargs["exif"] = exif
    image.save(buffer, fmt, **kwargs)
    return buffer.getvalue()


class PrepareTests(SimpleTestCase):
    def check_jpeg(self, data):
        self.assertLessEqual(len(data), faces.MAX_BYTES)
        image = Image.open(io.BytesIO(data))
        self.assertEqual(image.format, "JPEG")
        return image

    def test_large_png_becomes_small_portrait_jpeg(self):
        image = self.check_jpeg(faces.prepare(noisy(900, 700)))
        self.assertLessEqual(image.height, faces.MAX_HEIGHT)
        self.assertAlmostEqual(image.width / image.height, 3 / 4, delta=0.02)

    def test_large_jpeg_from_a_file(self):
        self.check_jpeg(faces.prepare(io.BytesIO(noisy(1200, 1600, "JPEG"))))

    def test_exif_orientation_is_applied(self):
        # 6 = rotate 90: a landscape file that is really a portrait photo.
        upright = Image.open(io.BytesIO(faces.prepare(noisy(400, 300, "JPEG", 6))))
        self.assertGreater(upright.height, upright.width)

    def test_too_small_or_corrupt_is_refused(self):
        with self.assertRaisesMessage(faces.FaceImageError, "too small"):
            faces.prepare(noisy(40, 40))
        with self.assertRaisesMessage(faces.FaceImageError, "not a readable image"):
            faces.prepare(b"definitely not an image")

    def test_digest_is_stable(self):
        self.assertEqual(faces.digest(b"abc"), faces.digest(b"abc"))
        self.assertNotEqual(faces.digest(b"abc"), faces.digest(b"abd"))
