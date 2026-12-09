"""
A simulated Canopi Gateway client (specs/005-cgw-lift-gateway, research R11).

It plays the gateway side of the contract against a running Nano: Register or
Login, KeepAlive, ChildStatus for one FaceID terminal and one lift board,
GwStatus, then whatever events it is asked to send. Requests from Nano are
answered OK (FaceID) or accepted (lift), and printed. The gateway repo's own
``tools/sim/cgw_sim.py`` is the opposite: a fake Nano for testing firmware.
"""

import asyncio
import datetime as dt
import json
import logging

from biometric.ebkn import codec

logger = logging.getLogger(__name__)


def gw_time(moment=None):
    return (moment or dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


class SimulatedGateway:
    def __init__(self, url, serial, fid, lift, token="", out=print):
        self.url, self.serial, self.fid, self.lift = url, serial, fid, lift
        self.token = token
        self.out = out
        self.trans = 0
        self.ws = None
        self.received = []

    def next_trans(self):
        self.trans += 1
        return str(self.trans)

    async def send(self, text):
        await self.ws.send(text)

    async def event(self, name, serial=None, trans=True, **fields):
        body = {"DeviceSerialNo": serial or self.serial}
        if trans:
            body["TransID"] = self.next_trans()
        body.update(fields)
        await self.send(codec.build_event(name, **body))

    async def answer(self, message):
        """Answer a request from Nano as the right device would."""
        serial = message.fields.get("DeviceSerialNo", "")
        self.out(f"<- {message.name} for {serial or self.serial}: {message.fields}")
        if serial.startswith("LIFT-"):
            reply = {
                "DeviceSerialNo": serial,
                "GwResult": "OK",
                "HttpStatus": "200",
                "result": "true",
                "message": "",
                "data": "",
            }
            reply.update(self.board_data(message))
        elif serial and serial != self.serial:
            reply = {"DeviceSerialNo": serial, "Result": "OK"}
            if message.name == "GetTime":
                reply["Time"] = codec.format_device_time()
        else:
            reply = {"DeviceSerialNo": self.serial, "Result": "OK"}
            if message.name == "GetGwStatus":
                reply.update(self.status_fields())
        await self.send(codec.build_response(message.name, **reply))

    def board_data(self, message):
        """Answers to the board page's read-only requests (T055/T056)."""
        try:
            index = int(message.fields.get("index") or 0)
        except (TypeError, ValueError):
            index = 0
        if message.name == "getDeviceInfo":
            return {
                "data": json.dumps(
                    {
                        "deviceKey": self.lift.split("-", 1)[-1],
                        "newLogCnt": 0,
                        "regPowCnt": 0,
                        "firmWareVer": "sim-board",
                        "doorType": 64,
                        "deviceType": 61,
                        "closeDelay": 5,
                    }
                )
            }
        if message.name == "getConfig":
            return {
                "data": json.dumps(
                    {"logSaveType": 1, "appFirstFloor": 1, "reVerify": 0}
                )
            }
        if message.name == "getLogCount":
            return {
                "data": json.dumps(
                    {"newLogCnt": 0, "oldLogCnt": 0, "readPos": 0, "writePos": 0}
                )
            }
        if message.name == "getUserPower":
            if index:
                return {"message": "complete"}
            return {
                "data": json.dumps(
                    {
                        "index": 1,
                        "cardSN": 99999,
                        "validStart": "2000-01-01 00:00:00",
                        "validEnd": "2099-12-31 23:00:00",
                        "password": "",
                        "isSuper": 0,
                        "times": 0,
                        "doorPower": [{"doorId": 1}, {"doorId": 5}],
                    }
                )
            }
        return {}

    def status_fields(self):
        return {
            "Time": gw_time(),
            "Firmware": "sim-0.1",
            "IP": "127.0.0.1",
            "RSSI": "-50",
            "QueuePending": "0",
            "Tls": "Off",
            "Sntp": "OK",
            "LiftTrigger": "wiegand",
            "LiftMode": "enable",
            "FidOnline": "1",
            "LiftOnline": "1",
        }

    async def session(self):
        if self.token:
            await self.send(
                codec.build_request(
                    "Login", DeviceSerialNo=self.serial, Token=self.token
                )
            )
        else:
            await self.send(
                codec.build_request(
                    "Register", DeviceSerialNo=self.serial, TerminalType="CGW"
                )
            )
        reply = codec.parse(await self.ws.recv())
        self.out(f"<- {reply.name}: {reply.fields}")
        if reply.name == "Register" and reply.fields.get("Token"):
            self.token = reply.fields["Token"]
            self.out(
                f"   token: {self.token}  (approve the gateway, then run with --token)"
            )
        return reply

    async def announce(self):
        for serial, kind in ((self.fid, "F500"), (self.lift, "CLIFT")):
            await self.event(
                "ChildStatus",
                serial=serial,
                TerminalType=kind,
                Firmware="sim-1.0",
                Online="1",
                LastSeen=gw_time(),
            )
        await self.event("GwStatus", **self.status_fields())

    async def reader(self, stop):
        while not stop.is_set():
            try:
                frame = await asyncio.wait_for(self.ws.recv(), 1.0)
            except asyncio.TimeoutError:
                continue
            message = codec.parse(frame)
            self.received.append(message)
            if message.kind == "Request":
                await self.answer(message)
            else:
                self.out(f"<- {message.kind} {message.name}: {message.fields}")

    async def keepalive(self, stop):
        while not stop.is_set():
            await self.event(
                "KeepAlive",
                trans=False,
                TerminalType="CGW",
                DevTime=codec.format_device_time(),
            )
            try:
                await asyncio.wait_for(stop.wait(), 30)
            except asyncio.TimeoutError:
                pass

    # -- scripted events ---------------------------------------------------------
    async def timelog(self, user_id, log_id):
        await self.event(
            "TimeLog_v2",
            serial=self.fid,
            LogID=str(log_id),
            UserID=str(user_id),
            Time=codec.format_device_time(),
            AttendStat="DutyOn",
            Action="FACE",
        )

    async def lift_open(self, user_id, floors, result="OK", reason=""):
        body = codec.build_event(
            "LiftOpen",
            DeviceSerialNo=self.lift,
            TransID=self.next_trans(),
            Time=gw_time(),
            UserID=str(user_id),
            cardSN=str(user_id),
            Trigger="wiegand",
            Result=result,
            Reason=reason,
            LatencyMs="420",
        )
        floors_xml = "".join(f"<FloorsOpened>{f}</FloorsOpened>" for f in floors)
        await self.send(body.replace("</Message>", floors_xml + "</Message>"))

    async def alarm(self, code):
        await self.event(
            "LiftLog",
            serial=self.lift,
            deviceKey=self.lift.split("-", 1)[1],
            havLog="1",
            cardSN="0",
            passTime=gw_time(),
            logType="1",
            operation="100",
            alarmCode=str(code),
            passStatus="0",
            deviceType="61",
        )

    async def run(self, script=None, seconds=20):
        from websockets.asyncio.client import connect

        stop = asyncio.Event()
        async with connect(self.url, max_size=2 * 1024 * 1024) as ws:
            self.ws = ws
            reply = await self.session()
            if reply.name == "Register" or reply.fields.get("Result") != "OK":
                return reply
            await self.announce()
            tasks = [
                asyncio.create_task(self.reader(stop)),
                asyncio.create_task(self.keepalive(stop)),
            ]
            if script is not None:
                await script(self)
            await asyncio.sleep(seconds)
            stop.set()
            await asyncio.gather(*tasks, return_exceptions=True)
            return reply
