"""Snapshot fetching: HTTP, RTSP, ONVIF and JPEG normalisation (T007)."""

import sys
from unittest.mock import MagicMock, patch

import numpy as np
from django.test import SimpleTestCase, override_settings

from platecam.snapshots import (
    SnapshotError,
    fetch_snapshot,
    forget_clients,
    normalise_image,
)

from .fixtures import jpeg_bytes, png_bytes


class FakeCamera:
    def __init__(
        self,
        mode="http",
        address="http://cam/snap.jpg",
        username="cam",
        password="pw",
    ):
        self.mode = mode
        self.address = address
        self.username = username
        self.password = password
        self.enabled = True


def fake_response(status=200, content=b"", body=None):
    response = MagicMock()
    response.status_code = status
    response.content = content if body is None else body
    return response


@override_settings(HORILLA_PLATE_SNAPSHOT_TIMEOUT=2.0)
class NormaliseImageTests(SimpleTestCase):
    def test_jpeg_and_png_are_accepted_as_jpeg(self):
        out = normalise_image(jpeg_bytes())
        self.assertTrue(out.startswith(b"\xff\xd8"))
        out = normalise_image(png_bytes())
        self.assertTrue(out.startswith(b"\xff\xd8"))

    def test_bad_or_empty_bytes_are_refused(self):
        for raw in (b"", b"<html>login</html>"):
            with self.assertRaises(SnapshotError):
                normalise_image(raw)


@override_settings(HORILLA_PLATE_SNAPSHOT_TIMEOUT=2.0)
class HttpSnapshotTests(SimpleTestCase):
    def setUp(self):
        forget_clients()
        self.addCleanup(forget_clients)

    def test_http_get_returns_normalised_image(self):
        camera = FakeCamera()
        with patch(
            "platecam.snapshots.requests.Session.get",
            return_value=fake_response(200, png_bytes()),
        ) as get:
            data = fetch_snapshot(camera)
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(get.call_args.args[0], camera.address)

    def test_digest_then_basic_fallback(self):
        camera = FakeCamera()
        responses = [fake_response(401), fake_response(200, jpeg_bytes())]
        with patch(
            "platecam.snapshots.requests.Session.get", side_effect=responses
        ) as get:
            data = fetch_snapshot(camera)
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            type(get.call_args_list[0].kwargs["auth"]).__name__, "HTTPDigestAuth"
        )
        self.assertEqual(
            type(get.call_args_list[1].kwargs["auth"]).__name__, "HTTPBasicAuth"
        )

    def test_http_error_and_network_error_are_readable(self):
        camera = FakeCamera()
        with patch(
            "platecam.snapshots.requests.Session.get", return_value=fake_response(500)
        ):
            with self.assertRaisesMessage(SnapshotError, "HTTP 500"):
                fetch_snapshot(camera)
        import requests

        with patch(
            "platecam.snapshots.requests.Session.get",
            side_effect=requests.ConnectionError("refused"),
        ):
            with self.assertRaisesMessage(SnapshotError, "did not answer"):
                fetch_snapshot(camera)


@override_settings(HORILLA_PLATE_SNAPSHOT_TIMEOUT=2.0)
class RtspSnapshotTests(SimpleTestCase):
    def setUp(self):
        forget_clients()
        self.addCleanup(forget_clients)

    def test_rtsp_reads_a_frame_and_injects_credentials(self):
        seen = {}
        image = jpeg_bytes()

        class Capture:
            def __init__(self, url):
                seen["url"] = url

            def isOpened(self):
                return True

            def read(self):
                return True, np.zeros((10, 10, 3), dtype=np.uint8)

            def release(self):
                seen["released"] = True

        class Buffer:
            def tobytes(self):
                return image

        fake_cv2 = MagicMock()
        fake_cv2.VideoCapture.side_effect = lambda url, *options: Capture(url)
        fake_cv2.imencode.return_value = (True, Buffer())
        camera = FakeCamera(mode="rtsp", address="rtsp://cam.local:554/stream1")
        with patch.dict(sys.modules, {"cv2": fake_cv2}):
            data = fetch_snapshot(camera)
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(seen["url"], "rtsp://cam:pw@cam.local:554/stream1")
        self.assertTrue(seen["released"])

    def test_rtsp_failures(self):
        fake_cv2 = MagicMock()
        capture = MagicMock()
        capture.isOpened.return_value = False
        fake_cv2.VideoCapture.return_value = capture
        with patch.dict(sys.modules, {"cv2": fake_cv2}):
            with self.assertRaisesMessage(SnapshotError, "did not answer"):
                fetch_snapshot(FakeCamera(mode="rtsp", address="rtsp://cam/x"))

        capture.isOpened.return_value = True
        capture.read.return_value = (False, None)
        with patch.dict(sys.modules, {"cv2": fake_cv2}):
            with self.assertRaisesMessage(SnapshotError, "did not return a frame"):
                fetch_snapshot(FakeCamera(mode="rtsp", address="rtsp://cam/x"))


CAPABILITIES = b"""<?xml version="1.0"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:trt="http://www.onvif.org/ver10/media/wsdl">
 <s:Body><trt:Capabilities><trt:Analytics><trt:XAddr>http://cam/onvif/analytics</trt:XAddr></trt:Analytics><trt:Device><trt:XAddr>http://cam/onvif/device_service</trt:XAddr></trt:Device><trt:Media><trt:XAddr>http://cam/onvif/media</trt:XAddr></trt:Media></trt:Capabilities></s:Body>
</s:Envelope>"""

PROFILES = b"""<?xml version="1.0"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:trt="http://www.onvif.org/ver10/media/wsdl"
 xmlns:tt="http://www.onvif.org/ver10/schema">
 <s:Body><trt:GetProfilesResponse><trt:Profiles token="prof-1"><tt:Name>main</tt:Name></trt:Profiles></trt:GetProfilesResponse></s:Body>
</s:Envelope>"""

SNAPSHOT_URI = b"""<?xml version="1.0"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:trt="http://www.onvif.org/ver10/media/wsdl"
 xmlns:tt="http://www.onvif.org/ver10/schema">
 <s:Body><trt:GetSnapshotUriResponse><trt:MediaUri><tt:Uri>http://cam/snap/1.jpg</tt:Uri></trt:MediaUri></trt:GetSnapshotUriResponse></s:Body>
</s:Envelope>"""

FAULT = b"""<?xml version="1.0"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
 <s:Body><s:Fault><s:Reason><s:Text>not authorized</s:Text></s:Reason></s:Fault></s:Body>
</s:Envelope>"""


@override_settings(HORILLA_PLATE_SNAPSHOT_TIMEOUT=2.0)
class OnvifSnapshotTests(SimpleTestCase):
    def setUp(self):
        forget_clients()
        self.addCleanup(forget_clients)

    def test_onvif_flow(self):
        camera = FakeCamera(mode="onvif", address="http://cam/onvif/device_service")

        def post(url, data, headers, auth, timeout):
            text = data.decode()
            if "GetCapabilities" in text:
                self.assertIn("PasswordDigest", text)
                self.assertIn("cam", text)
                return fake_response(200, CAPABILITIES)
            if "GetProfiles" in text:
                return fake_response(200, PROFILES)
            if "GetSnapshotUri" in text:
                self.assertIn("prof-1", text)
                return fake_response(200, SNAPSHOT_URI)
            raise AssertionError("unexpected SOAP body")

        with patch(
            "platecam.snapshots.requests.Session.post", side_effect=post
        ) as post_mock:
            with patch(
                "platecam.snapshots.requests.Session.get",
                return_value=fake_response(200, jpeg_bytes()),
            ) as get_mock:
                data = fetch_snapshot(camera)
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(
            [call.args[0] for call in post_mock.call_args_list],
            [
                "http://cam/onvif/device_service",
                "http://cam/onvif/media",
                "http://cam/onvif/media",
            ],
        )
        self.assertEqual(get_mock.call_args.args[0], "http://cam/snap/1.jpg")

    def test_onvif_fault_is_a_readable_error(self):
        camera = FakeCamera(mode="onvif", address="http://cam/onvif/device_service")
        with patch(
            "platecam.snapshots.requests.Session.post",
            return_value=fake_response(200, FAULT),
        ):
            with self.assertRaisesMessage(SnapshotError, "not authorized"):
                fetch_snapshot(camera)

    def test_unexpected_error_does_not_leak_the_address(self):
        camera = FakeCamera(mode="rtsp", address="rtsp://cam.local/x")
        fake_cv2 = MagicMock()
        fake_cv2.VideoCapture.side_effect = RuntimeError("rtsp://cam:pw@cam.local/x")
        with patch.dict(sys.modules, {"cv2": fake_cv2}):
            with self.assertLogs("platecam.snapshots", "WARNING") as logs:
                with self.assertRaises(SnapshotError) as raised:
                    fetch_snapshot(camera)
        self.assertNotIn("pw@", str(raised.exception) + "".join(logs.output))
