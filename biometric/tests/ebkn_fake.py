"""A scripted terminal socket for driving the real gateway without a network."""

import asyncio

from biometric.ebkn import codec, gateway


class ScriptedTerminal:
    """
    Stands in for a terminal's WebSocket. Every request the gateway sends is
    answered by ``responder(message) -> dict | None`` (None = no answer).
    """

    def __init__(self, gw, terminal_id, serial, responder=None):
        self.gw = gw
        self.sent = []
        self.closed = False
        self.responder = responder or (lambda message: {"Result": "OK"})
        self.conn = gateway.Connection(
            ws=self, terminal_id=terminal_id, serial=serial, trusted=True
        )
        gw.by_terminal[terminal_id] = self.conn

    async def send(self, text):
        message = codec.parse(text)
        self.sent.append(message)
        if message.kind != "Request":
            return
        reply = self.responder(message)
        if reply is None:
            return
        frame = codec.build_response(message.name, **reply)
        asyncio.get_running_loop().call_soon(
            lambda: asyncio.ensure_future(self.gw.handle_frame(self.conn, frame))
        )

    async def close(self):
        self.closed = True

    def requests(self, name=None):
        return [m for m in self.sent if m.kind == "Request" and name in (None, m.name)]


async def drain(gw, hook):
    """Run one poll hook and wait for every task it spawned."""
    await hook(gw)
    while gw._tasks:
        await asyncio.gather(*list(gw._tasks), return_exceptions=True)
