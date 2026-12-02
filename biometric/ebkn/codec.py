"""
Parse and build EBKN terminal messages.

Every frame is one XML document, ``<?xml version="1.0"?><Message>...</Message>``,
whose first child names it: ``<Request>``, ``<Response>`` or ``<Event>``. The
input comes from the network, so it is parsed with defusedxml, which refuses
DTDs and entity declarations (billion laughs, XXE).

Times look like ``2026-1-7-T10:16:40Z``. Despite the ``Z`` this is the
terminal's local wall-clock time, not UTC (research R10), so it is read and
written in the app's TIME_ZONE.
"""

import base64
import re
from dataclasses import dataclass, field
from datetime import datetime
from xml.sax.saxutils import escape

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from django.conf import settings
from django.utils import timezone

KINDS = ("Request", "Response", "Event")

# Firmware versions name the same field differently (reference xml-handler.js).
ALIASES = {
    "LogID": ("LogID", "LogId", "ID"),
    "UserID": ("UserID", "UserCode", "UID"),
    "Time": ("Time", "DateTime", "Date"),
    "AttendStat": ("AttendStat", "Status", "State"),
    "VerifyMode": ("VerifyMode", "Verify", "Mode"),
    "TransID": ("TransID", "TransId", "TID"),
    "DevTime": ("DevTime", "Time", "DateTime", "DeviceTime"),
}


class CodecError(ValueError):
    """The frame is not a message this gateway accepts."""


@dataclass
class Message:
    """A parsed frame: its kind (Request/Response/Event), name and fields."""

    kind: str
    name: str
    fields: dict = field(default_factory=dict)

    def get(self, key, default=""):
        """Field value by canonical name, trying the known aliases."""
        for alias in ALIASES.get(key, (key,)):
            value = self.fields.get(alias)
            if value not in (None, ""):
                return value
        return default


def max_message_bytes():
    return getattr(settings, "HORILLA_EBKN_MAX_MESSAGE_BYTES", 2 * 1024 * 1024)


def parse(frame):
    """Parse one frame (bytes or str) into a Message, or raise CodecError."""
    if isinstance(frame, str):
        size = len(frame.encode("utf-8"))
    else:
        size = len(frame)
    if size > max_message_bytes():
        raise CodecError(f"message of {size} bytes is over the limit")
    try:
        root = SafeET.fromstring(frame, forbid_dtd=True)
    except DefusedXmlException as error:
        raise CodecError(f"refused XML: {error.__class__.__name__}") from error
    except SafeET.ParseError as error:
        raise CodecError(f"not XML: {error}") from error
    if root.tag != "Message":
        raise CodecError(f"root element is {root.tag!r}, not Message")

    kind = name = None
    fields = {}
    for child in root:
        text = (child.text or "").strip()
        if child.tag in KINDS and kind is None:
            kind, name = child.tag, text
        elif child.tag == "Reuqest" and kind is None:  # typo in some firmware
            kind, name = "Request", text
        else:
            fields[child.tag] = text
    if not kind or not name:
        raise CodecError("message has no Request, Response or Event")
    return Message(kind=kind, name=name, fields=fields)


def _build(kind, name, fields):
    parts = ['<?xml version="1.0"?><Message>', f"<{kind}>{escape(name)}</{kind}>"]
    for key, value in fields.items():
        if value is None:
            continue
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"bad field name {key!r}")
        parts.append(f"<{key}>{escape(str(value))}</{key}>")
    parts.append("</Message>")
    return "".join(parts)


def build_request(name, **fields):
    return _build("Request", name, fields)


def build_response(name, **fields):
    return _build("Response", name, fields)


def build_event(name, **fields):
    """Used by the simulator and tests: what a terminal sends."""
    return _build("Event", name, fields)


_TIME_RE = re.compile(
    r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})(?:-?T|\s+)(\d{1,2}):(\d{1,2}):(\d{1,2})"
    r"(?:\.\d+)?Z?\s*$"
)


def parse_device_time(value):
    """Terminal time text -> aware datetime in TIME_ZONE, or raise CodecError."""
    match = _TIME_RE.match(value or "")
    if not match:
        raise CodecError(f"bad terminal time {value!r}")
    try:
        naive = datetime(*(int(part) for part in match.groups()))
    except ValueError as error:
        raise CodecError(f"bad terminal time {value!r}") from error
    return timezone.make_aware(naive, timezone.get_default_timezone())


def format_device_time(moment=None):
    """Aware datetime (default now) -> terminal time text in TIME_ZONE."""
    moment = timezone.localtime(
        moment or timezone.now(), timezone.get_default_timezone()
    )
    return (
        f"{moment.year}-{moment.month}-{moment.day}-T"
        f"{moment.hour:02d}:{moment.minute:02d}:{moment.second:02d}Z"
    )


def encode_name(name):
    """Name field: base64 of UTF-16 LE (protocol document and reference)."""
    return base64.b64encode((name or "").encode("utf-16-le")).decode("ascii")


def decode_name(value):
    """Inverse of encode_name; NUL padding stripped. Bad input comes back as is."""
    try:
        raw = base64.b64decode(value or "", validate=True)
        return raw.decode("utf-16-le").replace("\x00", "").strip()
    except (ValueError, UnicodeDecodeError):
        return value or ""
