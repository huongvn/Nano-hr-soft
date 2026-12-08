"""
A scripted Canopi Gateway socket (specs/005-cgw-lift-gateway, T006): drives
the real /cgw/ handling without a network, like ebkn_fake.ScriptedTerminal.
"""

import asyncio

from asgiref.sync import async_to_sync

from biometric.cgw import connection as cgw
from biometric.ebkn import codec


def ok_responder(message):
    """Default device behaviour: FID requests OK, lift requests accepted."""
    serial = message.fields.get("DeviceSerialNo", "")
    if serial.startswith("LIFT-"):
        return {
            "DeviceSerialNo": serial,
            "GwResult": "OK",
            "HttpStatus": "200",
            "result": "true",
            "message": "",
            "data": "",
        }
    reply = {"Result": "OK"}
    if serial:
        reply = {"DeviceSerialNo": serial, **reply}
    return reply


class FakeWs:
    def __init__(self, owner):
        self.owner = owner
        self.closed = False

    async def send(self, text):
        await self.owner.received(text)

    async def close(self):
        self.closed = True


class ScriptedCgw:
    """
    One gateway socket. ``send_*`` push frames into Nano; everything Nano sends
    is kept in ``sent``; requests are answered by ``responder(message)``
    (return None to stay silent).
    """

    def __init__(self, gw, serial="CGW-00000000F001", responder=None):
        self.gw = gw
        self.serial = serial
        self.sent = []
        self.raw = []  # (message, text): nested lift XML is checked on the text
        self.responder = responder or ok_responder
        self.ws = FakeWs(self)
        self.conn = cgw.CgwConnection(ws=self.ws, ip="10.0.0.9")
        self.trans_id = 0

    # -- what Nano sent ---------------------------------------------------------
    async def received(self, text):
        message = codec.parse(text)
        self.sent.append(message)
        self.raw.append((message, text))
        if message.kind != "Request":
            return
        reply = self.responder(message)
        if reply is None:
            return
        frame = codec.build_response(message.name, **reply)
        asyncio.get_running_loop().call_soon(
            lambda: asyncio.ensure_future(cgw.handle_frame(self.gw, self.conn, frame))
        )

    def responses(self, name=None, serial=None):
        return [
            m
            for m in self.sent
            if m.kind == "Response"
            and name in (None, m.name)
            and serial in (None, m.fields.get("DeviceSerialNo"))
        ]

    def raw_requests(self, name):
        return [text for m, text in self.raw if m.kind == "Request" and m.name == name]

    def requests(self, name=None, serial=None):
        return [
            m
            for m in self.sent
            if m.kind == "Request"
            and name in (None, m.name)
            and serial in (None, m.fields.get("DeviceSerialNo"))
        ]

    # -- pushing frames into Nano -----------------------------------------------------
    def frame(self, frame):
        async def go():
            await cgw.handle_frame(self.gw, self.conn, frame)
            await settle(self.gw)

        async_to_sync(go)()

    def next_trans(self):
        self.trans_id += 1
        return str(self.trans_id)

    def register(self):
        self.frame(
            codec.build_request(
                "Register", DeviceSerialNo=self.serial, TerminalType="CGW"
            )
        )
        return self.responses("Register")[-1]

    def login(self, token):
        self.frame(
            codec.build_request("Login", DeviceSerialNo=self.serial, Token=token)
        )
        return self.responses("Login")[-1]

    def event(self, name, serial=None, trans=True, **fields):
        body = {"DeviceSerialNo": serial or self.serial}
        if trans:
            body["TransID"] = self.next_trans() if trans is True else str(trans)
        body.update(fields)
        self.frame(codec.build_event(name, **body))

    def child_status(self, serial, terminal_type, online="1", last_seen=None, **kw):
        self.event(
            "ChildStatus",
            serial=serial,
            TerminalType=terminal_type,
            Firmware=kw.get("firmware", "1.0"),
            Online=online,
            LastSeen=last_seen or "2026-12-07 10:00:00",
        )


async def settle(gw):
    """Wait for every task the gateway spawned (login hooks, drains)."""
    for _ in range(50):
        await asyncio.sleep(0)
        if not gw._tasks:
            break
        await asyncio.gather(*list(gw._tasks), return_exceptions=True)
