"""
Run a simulated Canopi Gateway against this server (specs/005-cgw-lift-gateway).

    python manage.py cgw_simulate --url ws://ebkn:8770/cgw/ --serial CGW-00000000F001
    # approve the gateway, then:
    python manage.py cgw_simulate --token <token> --timelog 1001 --lift-open 1001:1,5
"""

import asyncio

from django.core.management.base import BaseCommand

from biometric.cgw.simulator import SimulatedGateway


class Command(BaseCommand):
    help = "Connect a simulated Canopi Gateway (FaceID + lift) to the /cgw/ endpoint."

    def add_arguments(self, parser):
        parser.add_argument("--url", default="ws://ebkn:8770/cgw/")
        parser.add_argument("--serial", default="CGW-00000000F001")
        parser.add_argument("--fid", default="FHUI-FID-1")
        parser.add_argument("--lift", default="LIFT-00000000000FF001")
        parser.add_argument("--token", default="")
        parser.add_argument("--seconds", type=int, default=20)
        parser.add_argument("--timelog", action="append", default=[], metavar="USER_ID")
        parser.add_argument(
            "--lift-open", action="append", default=[], metavar="USER_ID:F1,F2"
        )
        parser.add_argument("--alarm", action="append", type=int, default=[])

    def handle(self, *args, **opts):
        sim = SimulatedGateway(
            opts["url"],
            opts["serial"],
            opts["fid"],
            opts["lift"],
            token=opts["token"],
            out=self.stdout.write,
        )

        async def script(gw):
            for n, user in enumerate(opts["timelog"], 1):
                await gw.timelog(user, 9000 + n)
            for item in opts["lift_open"]:
                user, _sep, floors = item.partition(":")
                await gw.lift_open(user, [f for f in floors.split(",") if f])
            for code in opts["alarm"]:
                await gw.alarm(code)

        asyncio.run(sim.run(script=script, seconds=opts["seconds"]))
