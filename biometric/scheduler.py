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


STALE_RECALCULATION = timedelta(hours=2)


def run_ebkn_recalculations():
    """
    Run queued "Recalculate attendance" commands (FR-007c) here, in the
    scheduler process: a long recalculation must not hold a web worker or the
    gateway's database thread. Each day is its own short transaction; progress
    is written to the command so the popup can show it.
    """
    from datetime import date

    from biometric.ebkn import logs
    from biometric.models import EbknCommand

    now = timezone.now()
    EbknCommand.objects.filter(
        kind=EbknCommand.RECALCULATE,
        status="running",
        created_at__lt=now - STALE_RECALCULATION,
    ).update(
        status="failed",
        result={"error": "Interrupted; run it again."},
        finished_at=now,
    )
    for command in EbknCommand.objects.filter(
        kind=EbknCommand.RECALCULATE, status="queued"
    ).order_by("created_at"):
        claimed = EbknCommand.objects.filter(pk=command.pk, status="queued").update(
            status="running", result={"progress": 0, "total": 0}
        )
        if not claimed:
            continue
        args = command.args or {}

        def report(done, total, pk=command.pk):
            EbknCommand.objects.filter(pk=pk).update(
                result={"progress": done, "total": total}
            )

        try:
            result = logs.recompute_range(
                command.terminal,
                date.fromisoformat(args["begin"]),
                date.fromisoformat(args["end"]),
                bool(args.get("use_current_shift")),
                progress=report,
            )
        except Exception as error:
            logger.exception("EBKN recalculation %s failed", command.pk)
            command.finish("failed", {"error": str(error)[:500]})
            continue
        result.update(args)
        command.finish("done", result)
        logger.info("EBKN recalculation %s done: %s", command.pk, result)


register_job(
    run_ebkn_recalculations,
    "interval",
    job_id="biometric.run_ebkn_recalculations",
    seconds=30,
)


register_job(
    trim_ebkn_snapshots,
    "cron",
    job_id="biometric.trim_ebkn_snapshots",
    hour=2,
    minute=30,
    misfire_grace_time=3600 * 6,
)
