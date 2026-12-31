"""
Recognition snapshots on the attendance activity detail (FR-020).

Added from biometric through the framework's extension points, so the
attendance app keeps no reference to biometric: a method injected into
AttendanceActivity (_inherit) and a detail view that adds one body row
(HorillaViewInheritMixin). Imported from BiometricConfig.ready() only when
attendance is installed.
"""

from datetime import timedelta

from django.apps import apps
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from attendance.cbv.attendance_activity import AttendanceDetailView
from horilla.inherit import HorillaViewInheritMixin
from horilla.models import HorillaModel

MATCH_WINDOW = timedelta(minutes=1)


def snapshots_for(activity):
    """Snapshots of the recognitions at this activity's check-in and check-out."""
    from django.db.models import Q

    from biometric.models import EbknLog

    times = [t for t in (activity.in_datetime, activity.out_datetime) if t]
    if not times:
        return []
    window = Q()
    for moment in times:
        window |= Q(punched_at__range=(moment - MATCH_WINDOW, moment + MATCH_WINDOW))
    return list(
        EbknLog.objects.filter(window, employee_id=activity.employee_id)
        .exclude(snapshot="")
        .exclude(snapshot__isnull=True)
        .order_by("punched_at")
    )


class AttendanceActivitySnapshots(HorillaModel):
    _inherit = "attendance.AttendanceActivity"

    def ebkn_snapshots_html(self):
        logs = snapshots_for(self)
        if not logs:
            return ""
        thumbs = format_html_join(
            "",
            '<a href="{0}" target="_blank" rel="noopener" class="me-2">'
            '<img src="{0}" alt="{1}" title="{1}" '
            'style="height:96px;width:72px;object-fit:cover;border-radius:4px"></a>',
            (
                (log.snapshot.url, log.punched_at.strftime("%Y-%m-%d %H:%M:%S"))
                for log in logs
            ),
        )
        return format_html(
            '<div class="oh-timeoff-modal__stat"><span class="oh-timeoff-modal__stat-title">'
            "{}</span><div>{}</div></div>",
            _("Recognition snapshot"),
            thumbs,
        )

    def plate_captures_html(self):
        if not apps.is_installed("platecam"):
            return ""
        from platecam.attendance_ext import plate_captures_html

        return plate_captures_html(self)


class AttendanceDetailWithSnapshots(HorillaViewInheritMixin, AttendanceDetailView):
    _inherit = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.body = list(self.body) + [
            (_("Recognition snapshot"), "ebkn_snapshots_html", True)
        ]
        if apps.is_installed("platecam"):
            self.body.append((_("Plate camera"), "plate_captures_html", True))
