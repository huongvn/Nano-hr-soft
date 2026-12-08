"""
Lift board requests and responses as XML (contract §4, research R6).

The gateway converts each vendor API 1:1: same command name, same field names;
arrays are repeated tags, an empty array is ``<k Empty="Yes"/>``. Nano only
builds the APIs it needs, from an allowlist with each API's field types, and
refuses unknown fields instead of guessing (contract §4.1). Commands that could
lock the board out or wipe it are never built (FR-014, D26/D27).
"""

from dataclasses import dataclass
from xml.sax.saxutils import escape

from defusedxml import ElementTree as SafeET

TERMINAL_TYPE = "CLIFT"

FORBIDDEN = {
    "setPassword",
    "setLogCallBack",
    "resetDevice",
    "deleteAllUserPower",
    "deleteAllUserManager",
    "setTime",  # the gateway sets the board clock itself (D21)
}

DOOR = {"doorId": int}
POWER_ENTRY = {
    "opType": int,
    "cardSN": str,
    "Name": str,
    "password": str,
    "isSuper": int,
    "beginExpDate": str,
    "endExpDate": str,
    "passTimes": int,
    "timeGroup": int,
    "accNo": int,
    "isManager": int,
    "doorPower": [DOOR],
}
SCHEMAS = {
    "setUserPower": {"powerList": [POWER_ENTRY]},
    "getUserPower": {"index": int, "accNo": int},
    "getDeviceInfo": {},
    "getConfig": {},
    "getLogCount": {},
    "openDoorControl": {"doorId": int},
}


class ForbiddenApi(ValueError):
    """A lift command Nano must never send."""


def _xml(name, value, schema):
    if isinstance(schema, list):
        item_schema = schema[0]
        if not value:
            return f'<{name} Empty="Yes"/>'
        return "".join(_xml(name, item, item_schema) for item in value)
    if isinstance(schema, dict):
        unknown = set(value) - set(schema)
        if unknown:
            raise ValueError(f"unknown field(s) for {name}: {sorted(unknown)}")
        inner = "".join(
            _xml(key, value[key], schema[key]) for key in schema if key in value
        )
        return f"<{name}>{inner}</{name}>"
    if schema is int:
        return f"<{name}>{int(value)}</{name}>"
    return f"<{name}>{escape(str(value if value is not None else ''))}</{name}>"


def build(name, payload, serial):
    """The full request message for one lift API."""
    if name in FORBIDDEN:
        raise ForbiddenApi(name)
    if name not in SCHEMAS:
        raise ValueError(f"lift API {name!r} is not used by Nano")
    schema = SCHEMAS[name]
    unknown = set(payload) - set(schema)
    if unknown:
        raise ValueError(f"unknown field(s) for {name}: {sorted(unknown)}")
    body = "".join(
        _xml(key, payload[key], schema[key]) for key in schema if key in payload
    )
    return (
        '<?xml version="1.0"?><Message>'
        f"<Request>{name}</Request>"
        f"<DeviceSerialNo>{escape(serial)}</DeviceSerialNo>"
        f"<TerminalType>{TERMINAL_TYPE}</TerminalType>"
        f"{body}</Message>"
    )


@dataclass
class LiftResult:
    ok: bool
    reason: str
    gw_result: str
    board_message: str
    fields: dict


def parse_response(message):
    """
    A lift answer (contract §4.1): the gateway's transport result, then the
    board's own ``result``. Only GwResult=OK with result=true is success.
    """
    fields = message.fields
    gw_result = (fields.get("GwResult") or fields.get("Result") or "").strip()
    board_ok = (fields.get("result") or "").strip().lower() == "true"
    board_message = (fields.get("message") or "").strip()
    reason = (fields.get("Reason") or "").strip()
    if gw_result == "OK" and board_ok:
        return LiftResult(True, "", gw_result, board_message, fields)
    if gw_result == "OK":
        why = board_message or "board refused"
        return LiftResult(False, f"board: {why}", gw_result, board_message, fields)
    why = reason or gw_result or "no answer"
    return LiftResult(
        False,
        f"{gw_result}: {why}" if reason else why,
        gw_result,
        board_message,
        fields,
    )


def parse_event(frame):
    """
    The fields of a lift event with arrays kept (contract §4.3, §4.4): a tag
    that repeats becomes a list; a tag with children (``lockStatus``) becomes a
    dict, so repeated ones give a list of dicts. The codec has already refused
    unsafe or oversized XML; this parses the same frame again.
    """
    root = SafeET.fromstring(frame, forbid_dtd=True)
    collected = {}
    for child in root:
        if len(child):
            value = {sub.tag: (sub.text or "").strip() for sub in child}
        else:
            value = (child.text or "").strip()
        collected.setdefault(child.tag, []).append(value)
    return {tag: v[0] if len(v) == 1 else v for tag, v in collected.items()}


def as_list(value):
    """A field that may repeat, always as a list ("" -> [])."""
    if isinstance(value, list):
        return value
    return [] if value in (None, "") else [value]
