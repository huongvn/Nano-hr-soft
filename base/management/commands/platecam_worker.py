"""
Run the plate-camera worker (specs/006-plate-cameras, R3).

The command lives in the core ``base`` app so the compose service is valid even
when the optional ``platecam`` module is switched off: it then logs and idles
instead of crash-looping.
"""

import logging
import signal
import threading

from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run the plate-camera worker: pull snapshots and read plates."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process every claimable capture, then exit.",
        )

    def _stop_event(self):
        stop = threading.Event()

        def _stop(signum, frame):
            logger.info("Received signal %s, stopping plate-camera worker", signum)
            stop.set()

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        return stop

    def handle(self, *args, **options):
        from django.apps import apps

        if not apps.is_installed("platecam"):
            self.stdout.write("platecam is disabled; nothing to do.")
            if options["once"]:
                return
            stop = self._stop_event()
            while not stop.is_set():
                stop.wait(60)
            return

        from platecam import worker

        if options["once"]:
            done = worker.run_until_idle()
            self.stdout.write(f"Processed {done} plate-capture job(s).")
            return

        stop = self._stop_event()
        self.stdout.write("Plate-camera worker started.")
        worker.run_forever(stop_event=stop)
