"""
Run the EBKN FaceID gateway: the WebSocket server the terminals connect to.

    python manage.py run_ebkn_gateway [--port 8770]
    python manage.py run_ebkn_gateway --check     # healthcheck

Deploy it as its own service with **exactly one replica**: the gateway owns
each terminal's socket and its one-at-a-time request slot, so a second copy
would split terminals between processes and serve neither correctly.
"""

import asyncio
import logging
import signal

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)

HEALTHY_WITHIN_SECONDS = 90


class Command(BaseCommand):
    help = "Run the WebSocket gateway for EBKN FaceID terminals."

    def add_arguments(self, parser):
        parser.add_argument("--host", default="0.0.0.0")
        parser.add_argument("--port", type=int, default=None)
        parser.add_argument(
            "--check",
            action="store_true",
            help="Exit 0 if a running gateway wrote its heartbeat recently.",
        )

    def handle(self, *args, **options):
        from biometric.ebkn import gateway

        if options["check"]:
            age = gateway.heartbeat_age()
            if age is not None and age < HEALTHY_WITHIN_SECONDS:
                return
            raise SystemExit(1)

        if not apps.is_installed("biometric"):
            logger.info(
                "biometric is not installed; the EBKN gateway has nothing to do"
            )
            return

        # Story modules register their event handlers and hooks on import.
        from biometric.cgw import commands as cgw_commands  # noqa: F401  (005 hooks)
        from biometric.cgw import connection, lift_sync  # noqa: F401
        from biometric.ebkn import commands, logs, sync  # noqa: F401

        port = options["port"] or settings.HORILLA_EBKN_PORT
        asyncio.run(self._run(gateway.Gateway(), options["host"], port))

    async def _run(self, gw, host, port):
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        await gw.serve(host=host, port=port, stop=stop)
