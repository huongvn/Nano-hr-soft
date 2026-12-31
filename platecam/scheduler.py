"""Background job of the plate-camera module (specs/006-plate-cameras, R10)."""

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from horilla.scheduling import register_job

logger = logging.getLogger(__name__)

BATCH = 500


def trim_plate_captures():
    """Delete captures and their image files older than the retention period."""
    from platecam.models import PlateCapture

    days = max(int(getattr(settings, "HORILLA_PLATE_RETENTION_DAYS", 90)), 1)
    cutoff = timezone.now() - timedelta(days=days)
    removed = 0
    while True:
        batch = list(
            PlateCapture.objects.entire()
            .filter(created_at__lt=cutoff)
            .order_by("pk")[:BATCH]
        )
        if not batch:
            break
        for capture in batch:
            # post_delete deletes the image and crop files as well.
            capture.delete()
        removed += len(batch)
    logger.info("Deleted %s plate captures older than %s days", removed, days)
    return removed


register_job(
    trim_plate_captures,
    "cron",
    job_id="platecam.trim_plate_captures",
    hour=2,
    minute=45,
    misfire_grace_time=3600 * 6,
)
