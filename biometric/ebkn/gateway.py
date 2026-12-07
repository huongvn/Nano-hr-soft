"""
The EBKN gateway: one asyncio WebSocket server owning every terminal socket.

Run it with ``python manage.py run_ebkn_gateway`` as its own single-replica
service (research R1). Rules carried over from the production reference:

* The newest socket that **proves** a serial (Register, or Login with the
  right token) owns it; the previous socket is closed and its in-flight
  request fails.
* Responses carry no request id, so one request is in flight per terminal and
  a response is matched by its name (FR-023). Requests to different terminals
  never wait on each other.
* Events from a socket that is not trusted are neither stored nor
  acknowledged, so the terminal keeps them and re-sends after approval.

Database work runs through ``db()`` (``sync_to_async``). The story modules
plug in through ``EVENT_HANDLERS``, ``LOGIN_HOOKS`` and ``POLL_HOOKS``.
"""

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import close_old_connections, connection

from biometric.ebkn import codec, session

logger = logging.getLogger(__name__)

HEARTBEAT_FILE = os.environ.get(
    "HORILLA_EBKN_HEARTBEAT_FILE", "/tmp/ebkn-gateway-heartbeat"
)
POLL_SECONDS = 5
SWEEP_SECONDS = 30

# name -> async fn(gateway, conn, message); registered by the story modules.
EVENT_HANDLERS = {}
# async fn(gateway, conn) after a socket becomes trusted.
LOGIN_HOOKS = []
# async fn(gateway) on every poll tick and wake-up.
POLL_HOOKS = []


class TerminalUnavailable(Exception):
    """The terminal is not connected (or its socket was replaced)."""


class TerminalTimeout(Exception):
    """The terminal did not answer in time."""


def _run_db(fn, *args, **kwargs):
    # A long-lived process must drop broken or expired connections itself;
    # never inside a transaction (tests wrap everything in one).
    if not connection.in_atomic_block:
        close_old_connections()
    return fn(*args, **kwargs)


async def db(fn, *args, **kwargs):
    """Run blocking ORM code off the event loop."""
    return await sync_to_async(_run_db, thread_sensitive=True)(fn, *args, **kwargs)


@dataclass(eq=False)
class Connection:
    """One open socket and what it has proven."""

    ws: object
    ip: str = None
    terminal_id: int = None
    serial: str = None
    trusted: bool = False
    inflight: tuple = None  # (response name, future)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    closed: bool = False

    async def send(self, text):
        await self.ws.send(text)

    async def close(self):
        self.closed = True
        try:
            await self.ws.close()
        except Exception:  # pragma: no cover - already gone
            pass

    def fail_inflight(self, error):
        if self.inflight:
            _name, future = self.inflight
            self.inflight = None
            if not future.done():
                future.set_exception(error)


def peer_ip(ws):
    """The terminal's address; behind a trusted proxy, its X-Forwarded-For."""
    remote = getattr(ws, "remote_address", None)
    ip = remote[0] if remote else None
    try:
        from ipaddress import ip_address

        from horilla.client_ip import is_trusted_proxy

        headers = getattr(getattr(ws, "request", None), "headers", None)
        forwarded = headers.get("X-Forwarded-For") if headers else None
        if ip and forwarded and is_trusted_proxy(ip_address(ip)):
            return forwarded.split(",")[0].strip()
    except Exception:  # pragma: no cover - bad header: keep the peer
        pass
    return ip


class Gateway:
    def __init__(self):
        self.by_terminal = {}
        # Canopi gateways and their lift boards (specs/005-cgw-lift-gateway).
        self.by_gateway = {}
        self.by_board = {}
        self.wake_event = asyncio.Event()
        self._last_sweep = 0.0
        self._tasks = set()
        self._op_locks = {}

    def op_lock(self, terminal_id):
        """
        Held for a whole multi-request operation on one terminal (a sync
        drain, a log or user cursor), so two operations never interleave
        their requests and reset each other's cursor (reference
        withDeviceLock).
        """
        lock = self._op_locks.get(terminal_id)
        if lock is None:
            lock = self._op_locks[terminal_id] = asyncio.Lock()
        return lock

    # -- connection ownership ---------------------------------------------

    async def bind(self, conn, terminal_id, serial):
        previous = self.by_terminal.get(terminal_id)
        conn.terminal_id, conn.serial = terminal_id, serial
        self.by_terminal[terminal_id] = conn
        if previous is not None and previous is not conn:
            previous.fail_inflight(TerminalUnavailable(f"{serial} reconnected"))
            previous.terminal_id = None
            await previous.close()

    async def connection_closed(self, conn):
        conn.closed = True
        conn.fail_inflight(TerminalUnavailable(f"{conn.serial} disconnected"))
        if conn.terminal_id and self.by_terminal.get(conn.terminal_id) is conn:
            del self.by_terminal[conn.terminal_id]
            await db(session.disconnected, conn.terminal_id)

    # -- inbound ----------------------------------------------------------

    async def handle_frame(self, conn, frame):
        try:
            message = codec.parse(frame)
        except codec.CodecError as error:
            logger.warning("EBKN %s: refused frame: %s", conn.ip, error)
            return
        if message.kind == "Request":
            await self.handle_request(conn, message)
        elif message.kind == "Response":
            self.handle_response(conn, message)
        else:
            await self.handle_event(conn, message)

    async def handle_request(self, conn, message):
        serial = message.get("DeviceSerialNo")
        if message.name == "Register":
            result = await db(
                session.register, serial, message.get("TerminalType"), conn.ip
            )
            fields = {"DeviceSerialNo": serial}
            if result.token:
                fields["Token"] = result.token
            fields["Result"] = result.result
            if result.terminal_id:
                await self.bind(conn, result.terminal_id, serial)
                conn.trusted = False
            await conn.send(codec.build_response("Register", **fields))
            if result.close:
                await conn.close()
            return
        if message.name == "Login":
            result = await db(session.login, serial, message.get("Token"), conn.ip)
            if result.terminal_id:
                await self.bind(conn, result.terminal_id, serial)
                conn.trusted = result.trusted
            await conn.send(
                codec.build_response(
                    "Login", DeviceSerialNo=serial, Result=result.result
                )
            )
            if result.close:
                await conn.close()
            elif result.trusted:
                await self.on_trusted(conn)
            return
        await conn.send(codec.build_response(message.name, Result="OK"))

    def handle_response(self, conn, message):
        if conn.inflight and conn.inflight[0] == message.name:
            _name, future = conn.inflight
            conn.inflight = None
            if not future.done():
                future.set_result(message)
        else:
            logger.info(
                "EBKN %s: unexpected %s response", conn.serial or conn.ip, message.name
            )

    async def handle_event(self, conn, message):
        if conn.terminal_id is None:
            logger.info("EBKN %s: %s before Register/Login", conn.ip, message.name)
            return
        if message.name == "KeepAlive":
            server_time = await db(
                session.keep_alive, conn.terminal_id, message.get("DevTime"), conn.ip
            )
            await conn.send(
                codec.build_response("KeepAlive", Result="OK", ServerTime=server_time)
            )
            return
        if not conn.trusted:
            # Not stored, not acknowledged: the terminal keeps it.
            logger.info("EBKN %s: %s while not approved", conn.serial, message.name)
            return
        await db(session.touch, conn.terminal_id)
        handler = EVENT_HANDLERS.get(message.name)
        if handler is not None:
            await handler(self, conn, message)
        elif message.name in ("AdminLog", "AdminLog_v2"):
            await conn.send(
                codec.build_response(
                    message.name, TransID=message.get("TransID"), Result="OK"
                )
            )
        else:
            logger.info("EBKN %s: ignored event %s", conn.serial, message.name)

    async def on_trusted(self, conn):
        # Hooks send requests to this terminal, whose answers arrive on the
        # same socket the caller is reading: run them beside the read loop,
        # never inside it, or the reply could never be read.
        for hook in LOGIN_HOOKS:
            self.spawn(hook(self, conn), f"login hook {hook.__name__}")

    def spawn(self, coro, label):
        async def guarded():
            try:
                await coro
            except Exception:
                logger.exception("EBKN %s failed", label)

        task = asyncio.create_task(guarded())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    # -- outbound ---------------------------------------------------------

    async def request(self, terminal_id, name, timeout=None, **fields):
        """
        Send one request to a trusted terminal and wait for its response.
        Requests to the same terminal queue behind each other.
        """
        conn = self.by_terminal.get(terminal_id)
        if conn is None or not conn.trusted:
            raise TerminalUnavailable(f"terminal {terminal_id} is not connected")
        return await self.request_on(
            conn,
            name,
            codec.build_request(name, **fields),
            timeout=timeout,
            still_current=lambda: self.by_terminal.get(terminal_id) is conn,
        )

    async def request_on(self, conn, name, text, timeout=None, still_current=None):
        """
        Send one built request on ``conn`` and wait for the response named
        ``name``. One request at a time per connection (``conn.lock``); used
        for terminals, gateways and lift boards alike.
        """
        timeout = timeout or settings.HORILLA_EBKN_REQUEST_TIMEOUT
        async with conn.lock:
            if conn.closed or (still_current is not None and not still_current()):
                raise TerminalUnavailable(f"{conn.serial} reconnected")
            future = asyncio.get_running_loop().create_future()
            conn.inflight = (name, future)
            try:
                await conn.send(text)
                return await asyncio.wait_for(future, timeout)
            except asyncio.TimeoutError as error:
                raise TerminalTimeout(f"{name} on {conn.serial}") from error
            except TerminalUnavailable:
                raise
            except Exception as error:
                raise TerminalUnavailable(str(error)) from error
            finally:
                if conn.inflight and conn.inflight[1] is future:
                    conn.inflight = None

    # -- housekeeping -----------------------------------------------------

    async def refresh_trust(self):
        """Apply approve / block / re-register done in the web app to live sockets."""
        for terminal_id, conn in list(self.by_terminal.items()):
            state, _token_hash = await db(session.trust_of, terminal_id)
            if state is None or state == "blocked":
                await conn.close()
                await self.connection_closed(conn)
            elif state == "approved" and not conn.trusted:
                conn.trusted = True
                await self.on_trusted(conn)
            elif state == "pending" and conn.trusted:
                conn.trusted = False

    async def tick(self):
        await self.refresh_trust()
        now = time.monotonic()
        if now - self._last_sweep >= SWEEP_SECONDS:
            self._last_sweep = now
            stale = await db(session.mark_stale)
            for terminal_id in stale:
                conn = self.by_terminal.get(terminal_id)
                if conn is not None:
                    await conn.close()
                    await self.connection_closed(conn)
            write_heartbeat()
        for hook in POLL_HOOKS:
            try:
                await hook(self)
            except Exception:
                logger.exception("EBKN poll hook %s failed", hook)

    async def poll_loop(self, stop):
        while not stop.is_set():
            try:
                await self.tick()
            except Exception:
                logger.exception("EBKN poll tick failed")
            self.wake_event.clear()
            try:
                await asyncio.wait_for(self.wake_event.wait(), POLL_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def wake_listener(self, stop):
        url = getattr(settings, "REDIS_URL", None)
        if not url:
            return
        from biometric.ebkn.wake import CHANNEL

        while not stop.is_set():
            try:
                import redis.asyncio as aioredis

                client = aioredis.Redis.from_url(url)
                pubsub = client.pubsub()
                await pubsub.subscribe(CHANNEL)
                while not stop.is_set():
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=1.0
                    )
                    if message:
                        self.wake_event.set()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("EBKN wake listener: Redis unavailable, polling only")
                await asyncio.sleep(POLL_SECONDS)

    # -- server -----------------------------------------------------------

    async def handler(self, ws):
        path = getattr(getattr(ws, "request", None), "path", "") or ""
        if path.startswith("/cgw"):
            # Canopi Gateway sockets (specs/005-cgw-lift-gateway).
            from biometric.cgw import connection as cgw_connection

            await cgw_connection.serve(self, ws)
            return
        conn = Connection(ws=ws, ip=peer_ip(ws))
        try:
            async for frame in ws:
                await self.handle_frame(conn, frame)
        except Exception as error:
            logger.info("EBKN %s: connection ended: %s", conn.serial or conn.ip, error)
        finally:
            await self.connection_closed(conn)

    async def serve(self, host="0.0.0.0", port=None, stop=None, ready=None):
        from websockets.asyncio.server import serve

        stop = stop or asyncio.Event()
        port = port if port is not None else settings.HORILLA_EBKN_PORT
        await db(session.mark_all_disconnected)
        from biometric.cgw import session as cgw_session

        await db(cgw_session.mark_all_disconnected)
        async with serve(
            self.handler,
            host,
            port,
            max_size=settings.HORILLA_EBKN_MAX_MESSAGE_BYTES,
            ping_interval=30,
            ping_timeout=30,
        ) as server:
            self.port = server.sockets[0].getsockname()[1]
            logger.info("EBKN gateway listening on %s:%s", host, self.port)
            write_heartbeat()
            if ready is not None:
                ready.set()
            tasks = [
                asyncio.create_task(self.poll_loop(stop)),
                asyncio.create_task(self.wake_listener(stop)),
            ]
            await stop.wait()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


def write_heartbeat():
    try:
        with open(HEARTBEAT_FILE, "w", encoding="ascii") as handle:
            handle.write(str(int(time.time())))
    except OSError:  # pragma: no cover - read-only /tmp
        logger.warning("EBKN heartbeat file %s not writable", HEARTBEAT_FILE)


def heartbeat_age():
    try:
        return time.time() - os.path.getmtime(HEARTBEAT_FILE)
    except OSError:
        return None
