"""
A scripted EBKN terminal, for tests and for trying the gateway without hardware.

    python -m biometric.ebkn.simulator --url ws://ebkn:8770/ --serial SIM-0001 \\
        --punch 1001 [--offline-burst 3] [--photo face.jpg] [--token-file PATH]

It speaks Register / Login / KeepAlive / TimeLog_v2 and answers the server's
requests just enough (SetUserData, SetUserPhoto, EnrollFaceByPhoto, SetTime,
GetTime, GetFirstGlog/GetNextGlog, GetFirstUserData). The first run registers
and stores the issued token in ``--token-file``; later runs log in with it.
"""

import argparse
import asyncio
import base64
import os
from datetime import datetime

from biometric.ebkn import codec


class Simulator:
    def __init__(self, url, serial, terminal_type="SIM"):
        self.url = url
        self.serial = serial
        self.terminal_type = terminal_type
        self.token = None
        self.ws = None
        self.users = {}  # what the server pushed: user_id -> fields
        self.requests = []  # every request the server sent
        self._waiting = {}  # response name -> future
        self._reader = None
        self._trans = 0

    # -- connection ----------------------------------------------------------

    async def connect(self):
        from websockets.asyncio.client import connect

        self.ws = await connect(self.url)
        self._reader = asyncio.create_task(self._read())

    async def close(self):
        if self.ws is not None:
            await self.ws.close()
        if self._reader is not None:
            self._reader.cancel()

    @property
    def closed(self):
        from websockets.protocol import State

        return self.ws is None or self.ws.state is State.CLOSED

    async def _read(self):
        try:
            async for frame in self.ws:
                message = codec.parse(frame)
                if message.kind == "Response":
                    future = self._waiting.pop(message.name, None)
                    if future is not None and not future.done():
                        future.set_result(message)
                elif message.kind == "Request":
                    self.requests.append(message)
                    await self.ws.send(self._answer(message))
        except Exception:  # connection closed by the server
            pass
        finally:
            for future in self._waiting.values():
                if not future.done():
                    future.set_exception(ConnectionError("closed"))
                    future.exception()  # mark retrieved: the waiter may be gone
            self._waiting.clear()

    async def _exchange(self, frame, response_name, timeout=10):
        future = asyncio.get_running_loop().create_future()
        self._waiting[response_name] = future
        await self.ws.send(frame)
        return await asyncio.wait_for(future, timeout)

    # -- terminal -> server -----------------------------------------------

    async def register(self):
        reply = await self._exchange(
            codec._build(
                "Request",
                "Register",
                {"DeviceSerialNo": self.serial, "TerminalType": self.terminal_type},
            ),
            "Register",
        )
        if reply.get("Token"):
            self.token = reply.get("Token")
        return reply.get("Result")

    async def login(self):
        reply = await self._exchange(
            codec._build(
                "Request",
                "Login",
                {"DeviceSerialNo": self.serial, "Token": self.token or ""},
            ),
            "Login",
        )
        return reply.get("Result")

    async def keep_alive(self):
        reply = await self._exchange(
            codec.build_event("KeepAlive", DevTime=codec.format_device_time()),
            "KeepAlive",
        )
        return reply.get("ServerTime")

    async def punch(self, user_id, when=None, log_id=None, stat="Duty On", photo=None):
        """Send one recognition; returns the ack's Result (or None if none came)."""
        self._trans += 1
        fields = {
            "DeviceSerialNo": self.serial,
            "LogID": str(log_id if log_id is not None else self._trans),
            "UserID": str(user_id),
            "Time": codec.format_device_time(when),
            "AttendStat": stat,
            "Action": "FACE",
            "TransID": str(self._trans),
            "Photo": "Yes" if photo else "No",
        }
        if photo:
            fields["LogImage"] = base64.b64encode(photo).decode("ascii")
        try:
            reply = await self._exchange(
                codec.build_event("TimeLog_v2", **fields), "TimeLog_v2", timeout=5
            )
        except asyncio.TimeoutError:
            return None  # not acknowledged: a real terminal keeps it
        return reply.get("Result")

    # -- server -> terminal -----------------------------------------------

    def _answer(self, message):
        name = message.name
        fields = {"Result": "OK"}
        if name == "SetUserData":
            user_id = message.get("UserID")
            if message.get("Type") == "Delete":
                if self.users.pop(user_id, None) is None:
                    fields["Result"] = "Fail"
            else:
                self.users[user_id] = {
                    "name": codec.decode_name(message.get("Name")),
                    "enabled": message.get("Enabled"),
                    "face": self.users.get(user_id, {}).get("face", False),
                }
        elif name == "EnrollFaceByPhoto":
            user = self.users.get(message.get("UserID"))
            if user is None:
                fields = {"Result": "Fail", "Reason": "No such user"}
            else:
                user["face"] = True
        elif name == "GetTime":
            fields["Time"] = codec.format_device_time()
        elif name in ("GetFirstGlog", "GetNextGlog", "GetFirstUserData"):
            fields["Result"] = "Fail"  # nothing stored on this terminal
        fields.setdefault("DeviceSerialNo", self.serial)
        return codec.build_response(name, **fields)


async def _main(args):
    sim = Simulator(args.url, args.serial)
    if args.token_file and os.path.exists(args.token_file):
        with open(args.token_file, encoding="ascii") as handle:
            sim.token = handle.read().strip() or None
    await sim.connect()
    if sim.token is None:
        registered = await sim.register()
        print("Register:", registered)
        if registered != "OK":
            print(
                "Refused: add this serial in the app (Biometric devices), then run again."
            )
            await sim.close()
            return
        if args.token_file and sim.token:
            with open(args.token_file, "w", encoding="ascii") as handle:
                handle.write(sim.token)
    result = await sim.login()
    print("Login:", result)
    print("KeepAlive, server time:", await sim.keep_alive())
    if result == "OK" and args.punch:
        photo = None
        if args.photo:
            with open(args.photo, "rb") as handle:
                photo = handle.read()
        count = max(args.offline_burst, 1)
        for index in range(count):
            when = datetime.now().astimezone()
            print(
                "TimeLog",
                index + 1,
                "ack:",
                await sim.punch(args.punch, when, photo=photo),
            )
    elif result != "OK":
        print("Not approved yet: approve the terminal in the app, then run again.")
    await asyncio.sleep(args.linger)
    await sim.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--url", required=True)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--token-file")
    parser.add_argument("--punch", help="terminal user ID to recognise")
    parser.add_argument("--offline-burst", type=int, default=1)
    parser.add_argument("--photo", help="JPEG sent as the recognition snapshot")
    parser.add_argument(
        "--linger", type=float, default=2.0, help="seconds to stay connected"
    )
    args = parser.parse_args(argv)
    # Plain terminal client: only the codec needs Django settings (TIME_ZONE).
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "horilla.settings")
    import django

    django.setup()
    asyncio.run(_main(args))


if __name__ == "__main__":
    main()
