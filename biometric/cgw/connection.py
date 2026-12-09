"""
The `/cgw/` socket (research R1, R4; contract §1–§3).

One gateway socket carries frames for three devices, told apart by
DeviceSerialNo:

* the gateway itself: Register / Login / KeepAlive, GwStatus, GwAlert and the
  answers to gateway requests;
* the FaceID terminal behind it: an ordinary 002 terminal. It is bound in
  ``gateway.by_terminal`` through a ChildConnection, so every 002/004 path
  (sync, commands, logs, access) works unchanged. Outgoing frames get the
  child's routing tags; incoming ones go to the 002 frame handlers;
* the lift board (US3/US4).

ChildStatus reports create and update children; a child is bound only while
the gateway is trusted, the child approved and reported online.
"""

import logging
from dataclasses import dataclass, field

from biometric.cgw import events, liftxml
from biometric.cgw import session as cgw_session
from biometric.ebkn import codec
from biometric.ebkn.gateway import (
    POLL_HOOKS,
    Connection,
    TerminalUnavailable,
    db,
    peer_ip,
)

logger = logging.getLogger(__name__)

CONTROL_EVENTS = ("ChildStatus", "GwStatus", "GwAlert")
LIFT_EVENTS = ("LiftLog", "LiftOpen")
LIFT_EVENT_HANDLERS = {}  # name -> async fn(gateway, cgw_conn, board, message, frame)
GATEWAY_REQUESTS = frozenset({"GetGwStatus", "SetGwConfig", "RebootGw"})
LIFT_REQUESTS = frozenset(liftxml.SCHEMAS)


def add_routing(text, serial, terminal_type=""):
    """Insert DeviceSerialNo / TerminalType after <Message> when absent (§2.2)."""
    if "<DeviceSerialNo>" in text:
        return text
    tags = f"<DeviceSerialNo>{serial}</DeviceSerialNo>"
    if terminal_type:
        tags += f"<TerminalType>{terminal_type}</TerminalType>"
    return text.replace("<Message>", "<Message>" + tags, 1)


@dataclass(eq=False)
class CgwConnection(Connection):
    """The gateway's own socket. ``terminal_id`` holds the gateway id."""

    children: dict = field(default_factory=dict)  # FID serial -> ChildConnection
    boards: dict = field(default_factory=dict)  # LIFT serial -> board connection


@dataclass(eq=False)
class ChildConnection(Connection):
    """A device behind a gateway; its frames travel on the parent socket."""

    parent: CgwConnection = None
    terminal_type: str = ""

    async def send(self, text):
        if self.parent is None or self.parent.closed:
            raise TerminalUnavailable(f"{self.serial}: gateway disconnected")
        # 002 ACKs old TimeLogs with an empty <TransID></TransID>; the
        # contract says to leave the tag out (§2.4).
        text = text.replace("<TransID></TransID>", "")
        await self.parent.send(add_routing(text, self.serial, self.terminal_type))

    async def close(self):
        # Never closes the gateway socket: the child just stops being usable.
        self.closed = True


# -- database helpers (sync) -------------------------------------------------------


def _children_of(gateway_id):
    from biometric.models import EbknTerminal

    rows = EbknTerminal.objects.filter(gateway_id=gateway_id).values(
        "pk",
        "serial_no",
        "terminal_type",
        "state",
        "online_via_gateway",
        "device__company_id",
        "gateway__company_id",
    )
    # Bind-time backstop for the ChildStatus ownership rule (events._same_owner):
    # a child may move between gateways of one company, but ChildStatus never
    # changes its company. A mismatch here is a stale/inconsistent row (for
    # example, only the gateway FK was moved), so it must not be bound and used.
    return [
        row for row in rows if row["device__company_id"] == row["gateway__company_id"]
    ]


def _set_child_connected(terminal_id, connected):
    from django.utils import timezone

    from biometric.models import EbknTerminal

    updates = {"connected": connected}
    if connected:
        updates["last_seen"] = timezone.now()
    EbknTerminal.objects.filter(pk=terminal_id).update(**updates)


def _known_child_serials(gateway_id):
    from biometric.models import EbknTerminal

    return set(
        EbknTerminal.objects.filter(gateway_id=gateway_id).values_list(
            "serial_no", flat=True
        )
    )


# -- binding children ------------------------------------------------------------------


async def sync_children(gateway, conn):
    """Bind approved, online FaceID children of a trusted gateway; unbind the rest."""
    rows = await db(_children_of, conn.terminal_id) if conn.terminal_id else []
    wanted = {
        row["serial_no"]: row
        for row in rows
        if conn.trusted
        and not conn.closed
        and row["state"] == "approved"
        and row["online_via_gateway"]
    }
    for serial, child in list(conn.children.items()):
        if serial not in wanted or child.closed:
            await unbind_child(gateway, conn, serial)
    for serial, row in wanted.items():
        current = conn.children.get(serial)
        if current is not None and not current.closed:
            continue
        child = ChildConnection(
            ws=None,
            ip=conn.ip,
            parent=conn,
            terminal_type=row["terminal_type"] or "",
        )
        child.trusted = True
        await gateway.bind(child, row["pk"], serial)
        conn.children[serial] = child
        await db(_set_child_connected, row["pk"], True)
        await gateway.on_trusted(child)


async def unbind_child(gateway, conn, serial):
    child = conn.children.pop(serial, None)
    if child is None:
        return
    terminal_id = child.terminal_id
    await gateway.connection_closed(child)  # fails inflight, marks disconnected
    if terminal_id:
        await db(_set_child_connected, terminal_id, False)


# -- frames --------------------------------------------------------------------------


def _waiting(conn, name):
    return conn is not None and conn.inflight is not None and conn.inflight[0] == name


def _response_target(conn, name):
    """
    Contract §2.2: a response with no DeviceSerialNo belongs to the device that
    has that request outstanding. The command name picks the device kind; the
    payload is never used to guess.
    """
    if name in GATEWAY_REQUESTS:
        return conn if _waiting(conn, name) else None
    if name in LIFT_REQUESTS:
        for board in conn.boards.values():
            if _waiting(board, name):
                return board
        return None
    for child in conn.children.values():
        if _waiting(child, name):
            return child
    return conn if _waiting(conn, name) else None


async def _ack(conn, message, result="OK"):
    fields = {"DeviceSerialNo": message.get("DeviceSerialNo") or conn.serial}
    if message.get("TransID"):
        fields["TransID"] = message.get("TransID")
    fields["Result"] = result
    await conn.send(codec.build_response(message.name, **fields))


async def handle_frame(gateway, conn, frame):
    try:
        message = codec.parse(frame)
    except codec.CodecError as error:
        logger.warning("CGW %s: refused frame: %s", conn.serial or conn.ip, error)
        return
    serial = message.get("DeviceSerialNo")

    if message.kind == "Request" and message.name in ("Register", "Login"):
        await _session_request(gateway, conn, message)
        return
    if conn.terminal_id is None:
        logger.info("CGW %s: %s before Register/Login", conn.ip, message.name)
        return
    if message.kind == "Event" and message.name == "KeepAlive":
        server_time = await db(cgw_session.keep_alive, conn.terminal_id, conn.ip)
        await conn.send(
            codec.build_response(
                "KeepAlive",
                Result="OK",
                DevTime=message.get("DevTime") or None,
                ServerTime=server_time,
            )
        )
        return
    if not conn.trusted:
        # Not stored, not acknowledged: the gateway keeps it.
        logger.info("CGW %s: %s while not approved", conn.serial, message.name)
        return
    await db(cgw_session.touch, conn.terminal_id)

    if message.kind == "Event" and message.name in CONTROL_EVENTS:
        await _control_event(gateway, conn, message)
        return
    if message.kind == "Response" and not serial:
        target = _response_target(conn, message.name)
        if target is not None:
            gateway.handle_response(target, message)
            return
    if serial in conn.children:
        await gateway.handle_frame(conn.children[serial], frame)
        return
    if serial and serial.startswith(events.LIFT_PREFIX):
        board = conn.boards.get(serial)
        if message.kind == "Response" and board is not None:
            gateway.handle_response(board, message)
            return
        handler = LIFT_EVENT_HANDLERS.get(message.name)
        if message.kind == "Event" and handler is not None and board is not None:
            await handler(gateway, conn, board, message, frame)
            return
        logger.info("CGW %s: %s for %s not accepted", conn.serial, message.name, serial)
        return
    if message.kind == "Response" and (not serial or serial == conn.serial):
        gateway.handle_response(conn, message)
        return
    # Data for a device that is unknown or not approved: no ACK (contract §1.4).
    logger.info("CGW %s: %s for %s held", conn.serial, message.name, serial or "?")


async def _session_request(gateway, conn, message):
    serial = message.get("DeviceSerialNo")
    if message.name == "Register":
        result = await db(
            cgw_session.register, serial, message.get("TerminalType"), conn.ip
        )
        fields = {"DeviceSerialNo": serial}
        if result.token:
            fields["Token"] = result.token
        fields["Result"] = result.result
        if result.terminal_id:
            await bind_gateway(gateway, conn, result.terminal_id, serial)
            conn.trusted = False
        await conn.send(codec.build_response("Register", **fields))
        if result.close:
            await conn.close()
        return
    result = await db(cgw_session.login, serial, message.get("Token"), conn.ip)
    if result.terminal_id:
        await bind_gateway(gateway, conn, result.terminal_id, serial)
        conn.trusted = result.trusted
    await conn.send(
        codec.build_response("Login", DeviceSerialNo=serial, Result=result.result)
    )
    if result.close:
        await conn.close()
    elif result.trusted:
        await sync_children(gateway, conn)


async def _control_event(gateway, conn, message):
    try:
        if message.name == "ChildStatus":
            await db(events.child_status, conn.terminal_id, message.fields)
        elif message.name == "GwStatus":
            await db(events.gw_status, conn.terminal_id, message.fields)
        else:
            await db(events.gw_alert, conn.terminal_id, message.fields)
    except Exception:
        logger.exception("CGW %s: storing %s failed", conn.serial, message.name)
        await _ack(conn, message, "Fail")
        return
    await _ack(conn, message)
    if message.name == "ChildStatus":
        await sync_children(gateway, conn)
        for hook in CHILD_STATUS_HOOKS:
            await hook(gateway, conn)


CHILD_STATUS_HOOKS = []  # async fn(gateway, cgw_conn): board binding (US3)


# -- lift boards (US3) ------------------------------------------------------------------


def _boards_of(gateway_id):
    from biometric.models import LiftBoard

    return list(
        LiftBoard.objects.entire()
        .filter(gateway_id=gateway_id)
        .values("pk", "serial", "state", "online")
    )


async def sync_boards(gateway, conn):
    """Bind approved, online boards of a trusted gateway in ``gateway.by_board``."""
    rows = await db(_boards_of, conn.terminal_id) if conn.terminal_id else []
    wanted = {
        row["serial"]: row
        for row in rows
        if conn.trusted
        and not conn.closed
        and row["state"] == "approved"
        and row["online"]
    }
    for serial, board in list(conn.boards.items()):
        if serial not in wanted or board.closed:
            unbind_board(gateway, conn, serial)
    for serial, row in wanted.items():
        current = conn.boards.get(serial)
        if current is not None and not current.closed:
            continue
        board = ChildConnection(ws=None, ip=conn.ip, parent=conn, terminal_type="CLIFT")
        board.trusted = True
        board.terminal_id, board.serial = row["pk"], serial
        conn.boards[serial] = board
        gateway.by_board[row["pk"]] = board
        for hook in BOARD_BOUND_HOOKS:
            gateway.spawn(hook(gateway, row["pk"]), f"board bound {serial}")


def unbind_board(gateway, conn, serial):
    board = conn.boards.pop(serial, None)
    if board is None:
        return
    board.closed = True
    board.fail_inflight(TerminalUnavailable(f"{serial} unbound"))
    if gateway.by_board.get(board.terminal_id) is board:
        del gateway.by_board[board.terminal_id]


async def _unbind_all_boards(gateway, conn):
    for serial in list(conn.boards):
        unbind_board(gateway, conn, serial)


BOARD_BOUND_HOOKS = []  # async fn(gateway, board_id): drain its queue
CHILD_STATUS_HOOKS.append(sync_boards)


# -- gateway socket ownership ------------------------------------------------------------


async def bind_gateway(gateway, conn, gateway_id, serial):
    previous = gateway.by_gateway.get(gateway_id)
    conn.terminal_id, conn.serial = gateway_id, serial
    gateway.by_gateway[gateway_id] = conn
    if previous is not None and previous is not conn:
        # The newest connection wins (contract §1.3).
        await close_gateway(gateway, previous)


async def close_gateway(gateway, conn):
    conn.closed = True
    for serial in list(conn.children):
        await unbind_child(gateway, conn, serial)
    for hook in GATEWAY_CLOSED_HOOKS:
        await hook(gateway, conn)
    conn.fail_inflight(TerminalUnavailable(f"{conn.serial} disconnected"))
    try:
        await conn.ws.close()
    except Exception:  # pragma: no cover - already gone
        pass
    if conn.terminal_id and gateway.by_gateway.get(conn.terminal_id) is conn:
        del gateway.by_gateway[conn.terminal_id]
        await db(cgw_session.disconnected, conn.terminal_id)


GATEWAY_CLOSED_HOOKS = [_unbind_all_boards]


async def serve(gateway, ws):
    """Run one gateway socket until it closes."""
    conn = CgwConnection(ws=ws, ip=peer_ip(ws))
    try:
        async for frame in ws:
            await handle_frame(gateway, conn, frame)
    except Exception as error:
        logger.info("CGW %s: connection ended: %s", conn.serial or conn.ip, error)
    finally:
        if not conn.closed or (
            conn.terminal_id and gateway.by_gateway.get(conn.terminal_id) is conn
        ):
            await close_gateway(gateway, conn)


# -- poll hook: approvals done in the web app, silence, children ----------------------------


async def refresh_gateways(gateway):
    stale = set(await db(cgw_session.mark_stale))
    for gateway_id, conn in list(gateway.by_gateway.items()):
        state, _token = await db(cgw_session.trust_of, gateway_id)
        if gateway_id in stale or state is None or state == "blocked":
            await close_gateway(gateway, conn)
            continue
        conn.trusted = state == "approved"
        await sync_children(gateway, conn)
        for hook in CHILD_STATUS_HOOKS:
            await hook(gateway, conn)


POLL_HOOKS.append(refresh_gateways)


# -- lift history (US4) ------------------------------------------------------------------


async def _lift_event(gateway, conn, board, message, frame):
    """Store, then ACK (contract §1.4); a replay is ACKed without a second row."""
    try:
        fields = liftxml.parse_event(frame)
        await db(events.lift_event, board.terminal_id, message.name, fields)
    except Exception:
        logger.exception("CGW %s: storing %s failed", conn.serial, message.name)
        await _ack(conn, message, "Fail")
        return
    await _ack(conn, message)


for _name in LIFT_EVENTS:
    LIFT_EVENT_HANDLERS[_name] = _lift_event
