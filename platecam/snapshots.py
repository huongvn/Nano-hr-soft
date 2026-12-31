"""
Pull one snapshot from a plate camera: HTTP snapshot, RTSP frame, or ONVIF
(specs/006-plate-cameras, R4). Every path returns normalised JPEG bytes.
"""

import base64
import hashlib
import io
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime
from datetime import timezone as dt_timezone
from urllib.parse import quote, urlsplit, urlunsplit
from xml.sax.saxutils import escape

import requests
from defusedxml import ElementTree as SafeET
from django.conf import settings
from PIL import Image

from platecam import streams

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024
WS_SECURITY_NS = (
    "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
)
WS_UTILITY_NS = (
    "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
)


class SnapshotError(Exception):
    """The camera could not be reached or did not return an image."""


class _Client:
    """
    What is kept for one camera between photos (R13): a thread, whose digest nonce and
    HTTP connection stay valid, the login scheme that worked and the ONVIF address.
    """

    def __init__(self):
        self.executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="platecam-camera"
        )
        self.session = requests.Session()
        self.auth = None
        self.used = False
        self.snapshot_url = ""

    def request(self, method, url, camera, **options):
        """One request; a kept connection the camera has closed is opened again."""
        if self.auth is None and camera.username:
            self.auth = requests.auth.HTTPDigestAuth(camera.username, camera.password)
        send = getattr(self.session, method)
        reused, self.used = self.used, True
        try:
            return send(url, auth=self.auth, **options)
        except requests.Timeout:
            raise
        except requests.ConnectionError:
            if not reused:
                raise
            return send(url, auth=self.auth, **options)

    def close(self):
        self.executor.shutdown(wait=False)
        self.session.close()


MAX_CLIENTS = 64
_clients = {}
_clients_lock = threading.Lock()


def _client_key(camera):
    return (camera.mode, camera.address, camera.username, camera.password)


def _take_client(key):
    """A kept client nobody is using, or a new one."""
    with _clients_lock:
        free = _clients.get(key)
        return free.pop() if free else _Client()


def _keep_client(key, client):
    with _clients_lock:
        if key in _clients or len(_clients) < MAX_CLIENTS:
            _clients.setdefault(key, []).append(client)
            return
    client.close()


def forget_clients():
    with _clients_lock:
        clients = [client for free in _clients.values() for client in free]
        _clients.clear()
    for client in clients:
        client.close()


def fetch_snapshot(camera, timeout=None):
    """Pull one snapshot from ``camera`` and return JPEG bytes (R4)."""
    timeout = timeout or getattr(settings, "HORILLA_PLATE_SNAPSHOT_TIMEOUT", 5.0)
    fetch = {
        "http": _http_snapshot,
        "rtsp": _rtsp_snapshot,
        "onvif": _onvif_snapshot,
    }.get(camera.mode)
    if fetch is None:
        raise SnapshotError("The camera mode is not supported.")
    key = _client_key(camera)
    client = _take_client(key)
    keep = False
    # A hard overall timeout keeps a hanging RTSP/ONVIF call from holding the worker.
    try:
        data = client.executor.submit(fetch, camera, timeout, client).result(
            timeout=timeout
        )
        keep = True
    except FutureTimeout as error:
        raise SnapshotError("The camera did not answer in time.") from error
    except SnapshotError:
        raise
    except Exception as error:
        # The raw error may quote the address with its password: keep it out of
        # both the message and the log (FR-017).
        logger.warning("Plate camera snapshot failed: %s", type(error).__name__)
        raise SnapshotError("The camera could not send a photo.") from error
    finally:
        # After any failure the next photo starts afresh.
        if keep:
            _keep_client(key, client)
        else:
            client.close()
    return data


def normalise_image(raw):
    """Validate and re-encode a snapshot as JPEG; anything else is refused."""
    if not raw:
        raise SnapshotError("The camera sent an empty image.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise SnapshotError("The camera sent an image that is too large.")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image_format = image.format
            image.verify()
        if image_format not in ("JPEG", "PNG"):
            raise ValueError(f"{image_format} is not supported")
        with Image.open(io.BytesIO(raw)) as image:
            buffer = io.BytesIO()
            image.convert("RGB").save(buffer, "JPEG", quality=90)
            return buffer.getvalue()
    except SnapshotError:
        raise
    except Exception as error:
        raise SnapshotError("The camera did not return an image.") from error


# -- HTTP(S) ----------------------------------------------------------------------


def _http_get(url, camera, timeout, client):
    try:
        response = client.request("get", url, camera, timeout=timeout)
        if response.status_code == 401 and camera.username:
            client.auth = requests.auth.HTTPBasicAuth(camera.username, camera.password)
            response = client.request("get", url, camera, timeout=timeout)
    except requests.RequestException as error:
        raise SnapshotError("The camera did not answer.") from error
    if response.status_code != 200:
        raise SnapshotError(f"The camera answered HTTP {response.status_code}.")
    return response.content


def _http_snapshot(camera, timeout, client):
    return normalise_image(_http_get(camera.address, camera, timeout, client))


# -- RTSP -------------------------------------------------------------------------


def rtsp_url(camera):
    parts = urlsplit(camera.address)
    if camera.username and "@" not in parts.netloc:
        netloc = (
            f"{quote(camera.username, safe='')}:"
            f"{quote(camera.password, safe='')}@{parts.netloc}"
        )
        parts = parts._replace(netloc=netloc)
    return urlunsplit(parts)


def _rtsp_snapshot(camera, timeout, client):
    try:
        import cv2
    except ImportError as error:
        raise SnapshotError("RTSP needs OpenCV, which is not installed.") from error
    # The worker keeps the stream open; two seconds without a frame means it is stuck.
    frame = streams.next_frame(camera, min(timeout / 2, 2))
    if frame is None:
        capture = streams.open_video(rtsp_url(camera), timeout)
        try:
            if not capture.isOpened():
                raise SnapshotError("The RTSP camera did not answer.")
            ok, frame = capture.read()
        finally:
            capture.release()
        if not ok or frame is None:
            raise SnapshotError("The RTSP camera did not return a frame.")
    ok, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    if not ok:
        raise SnapshotError("The RTSP frame could not be saved.")
    return buffer.tobytes()  # our own encoding: nothing to check or strip


# -- ONVIF ------------------------------------------------------------------------


def _security_header(username, password):
    if not username:
        return ""
    nonce = os.urandom(16)
    created = datetime.now(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = base64.b64encode(
        hashlib.sha1(
            nonce + created.encode("utf-8") + (password or "").encode("utf-8")
        ).digest()
    ).decode("ascii")
    return (
        f'<wsse:Security xmlns:wsse="{WS_SECURITY_NS}" xmlns:wsu="{WS_UTILITY_NS}" '
        's:mustUnderstand="1"><wsse:UsernameToken>'
        f"<wsse:Username>{escape(username)}</wsse:Username>"
        '<wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/'
        'oasis-200401-wss-username-token-profile-1.0#PasswordDigest">'
        f"{digest}</wsse:Password>"
        '<wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/'
        'oasis-200401-wss-soap-message-security-1.0#Base64Binary">'
        f"{base64.b64encode(nonce).decode('ascii')}</wsse:Nonce>"
        f"<wsu:Created>{created}</wsu:Created>"
        "</wsse:UsernameToken></wsse:Security>"
    )


def _soap_envelope(body, username, password):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
        'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" '
        'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
        'xmlns:tt="http://www.onvif.org/ver10/schema">'
        f"<s:Header>{_security_header(username, password)}</s:Header>"
        f"<s:Body>{body}</s:Body></s:Envelope>"
    )


def _local(element):
    return element.tag.rsplit("}", 1)[-1]


def _find_text(root, *names):
    for node in root.iter():
        if _local(node) in names and (node.text or "").strip():
            return node.text.strip()
    return ""


def _media_address(capabilities):
    """The Media service's XAddr; every other service reports one too."""
    for node in capabilities.iter():
        if _local(node) == "Media":
            address = _find_text(node, "XAddr")
            if address:
                return address
    return ""


def _soap_post(url, body, camera, timeout, client):
    headers = {"Content-Type": "application/soap+xml; charset=utf-8"}
    try:
        response = client.request(
            "post",
            url,
            camera,
            data=_soap_envelope(body, camera.username, camera.password).encode("utf-8"),
            headers=headers,
            timeout=timeout,
        )
    except requests.RequestException as error:
        raise SnapshotError("The ONVIF camera did not answer.") from error
    if response.status_code != 200:
        raise SnapshotError(f"The ONVIF camera answered HTTP {response.status_code}.")
    try:
        root = SafeET.fromstring(response.content, forbid_dtd=True)
    except Exception as error:
        raise SnapshotError("The ONVIF camera sent an invalid answer.") from error
    for node in root.iter():
        if _local(node) == "Fault":
            reason = _find_text(node, "Text", "faultstring", "Reason")
            raise SnapshotError(f"The ONVIF camera refused: {reason or 'fault'}")
    return root


def _onvif_snapshot_url(camera, timeout, client):
    capabilities = _soap_post(
        camera.address,
        "<tds:GetCapabilities><tds:Category>All</tds:Category></tds:GetCapabilities>",
        camera,
        timeout,
        client,
    )
    media_url = _media_address(capabilities)
    if not media_url:
        raise SnapshotError("The ONVIF camera did not report its media address.")
    profiles = _soap_post(media_url, "<trt:GetProfiles/>", camera, timeout, client)
    token = ""
    for node in profiles.iter():
        if _local(node) == "Profiles" and node.attrib.get("token"):
            token = node.attrib["token"]
            break
    if not token:
        raise SnapshotError("The ONVIF camera has no media profile.")
    uri_root = _soap_post(
        media_url,
        "<trt:GetSnapshotUri><trt:ProfileToken>"
        f"{escape(token)}</trt:ProfileToken></trt:GetSnapshotUri>",
        camera,
        timeout,
        client,
    )
    snapshot_url = _find_text(uri_root, "SnapshotUri", "Uri")
    if not snapshot_url:
        raise SnapshotError("The ONVIF camera did not give a snapshot address.")
    return snapshot_url


def _onvif_snapshot(camera, timeout, client):
    if client.snapshot_url:
        try:
            return normalise_image(
                _http_get(client.snapshot_url, camera, timeout, client)
            )
        except SnapshotError:
            client.snapshot_url = ""  # some cameras hand out short-lived addresses
    url = _onvif_snapshot_url(camera, timeout, client)
    data = normalise_image(_http_get(url, camera, timeout, client))
    client.snapshot_url = url
    return data
