"""
Wake-up of the plate-camera worker (specs/006-plate-cameras, R13).

``notify`` sends a PostgreSQL NOTIFY in the current transaction, so the worker hears
of a queued capture the moment it is committed. The worker's polling covers a lost
notification and other databases.
"""

import logging
import select
import threading

from django.db import connection

logger = logging.getLogger(__name__)

CHANNEL = "platecam_work"
RETRY_SECONDS = 5


class Signal:
    """An event for several waiting threads that is never missed or left set."""

    def __init__(self):
        self.count = 0
        self._changed = threading.Condition()

    def set(self):
        with self._changed:
            self.count += 1
            self._changed.notify_all()

    def wait(self, seen, timeout):
        """Return once ``count`` has moved on from ``seen``, or after ``timeout``."""
        with self._changed:
            self._changed.wait_for(lambda: self.count != seen, timeout)


def notify():
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(f"NOTIFY {CHANNEL}")


def listen(signal, stop_event, ready=None):
    """Set ``signal`` on every notification until ``stop_event``; reconnects."""
    if connection.vendor != "postgresql":
        return
    try:
        while not stop_event.is_set():
            try:
                with connection.cursor() as cursor:
                    cursor.execute(f"LISTEN {CHANNEL}")
                raw = connection.connection
                signal.set()  # whatever was queued while nobody listened
                if ready is not None:
                    ready.set()
                while not stop_event.is_set():
                    if select.select([raw], [], [], 1.0)[0]:
                        raw.poll()
                        if raw.notifies:
                            raw.notifies.clear()
                            signal.set()
            except Exception:
                logger.warning("Plate camera wake-up lost its connection; polling")
                connection.close()
                stop_event.wait(RETRY_SECONDS)
    finally:
        connection.close()
