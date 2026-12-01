"""
Background jobs of the biometric app (loaded by run_scheduler).

trim_ebkn_snapshots applies the snapshot retention period (FR-022, Q1).
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from horilla.scheduling import register_job

logger = logging.getLogger(__name__)

BATCH = 500


def trim_ebkn_snapshots():
    """
    Delete recognition snapshots older than HORILLA_EBKN_SNAPSHOT_DAYS. The
    file goes and the field is cleared; the log and the attendance stay.
    """
    from biometric.models import EbknLog

    # At least a day: 0 or less would delete today's snapshots on every run.
    days = max(getattr(settings, "HORILLA_EBKN_SNAPSHOT_DAYS", 90), 1)
    cutoff = timezone.now() - timedelta(days=days)
    removed = 0
    while True:
        batch = list(
            EbknLog.objects.filter(punched_at__lt=cutoff)
            .exclude(snapshot="")
            .exclude(snapshot__isnull=True)
            .order_by("pk")[:BATCH]
        )
        if not batch:
            break
        for log in batch:
            try:
                log.snapshot.delete(save=False)
            except OSError:
                logger.warning("EBKN snapshot file %s already gone", log.snapshot.name)
        EbknLog.objects.filter(pk__in=[log.pk for log in batch]).update(snapshot="")
        removed += len(batch)
    logger.info("Deleted %s EBKN snapshots older than %s days", removed, days)
    return removed


register_job(
    trim_ebkn_snapshots,
    "cron",
    job_id="biometric.trim_ebkn_snapshots",
    hour=2,
    minute=30,
    misfire_grace_time=3600 * 6,
)
