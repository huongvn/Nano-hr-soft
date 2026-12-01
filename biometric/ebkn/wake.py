"""
Nudge the gateway after the web side queued work for it.

The database is the queue (research R2); this only shortens the wait from the
gateway's 5 s poll to well under a second. Losing a wake-up is harmless.
"""

import logging

from django.conf import settings

logger = logging.getLogger(__name__)

CHANNEL = "ebkn:wake"


def wake():
    url = getattr(settings, "REDIS_URL", None)
    if not url:
        return
    try:
        import redis

        client = redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
        client.publish(CHANNEL, "1")
    except Exception:  # pragma: no cover - Redis down: the poll covers it
        logger.debug("EBKN wake-up not sent", exc_info=True)
