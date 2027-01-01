"""
Plate captures on the attendance activity detail (specs/006-plate-cameras, R9).
Called from biometric/attendance_ext.py only when this app is installed.
"""

from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

MATCH_WINDOW = timedelta(minutes=1)


def captures_for(activity):
    """Captures linked to recognitions at this activity's check-in/check-out."""
    from platecam.models import PlateCapture

    times = [t for t in (activity.in_datetime, activity.out_datetime) if t]
    if not times:
        return []
    window = Q()
    for moment in times:
        window |= Q(event_at__range=(moment - MATCH_WINDOW, moment + MATCH_WINDOW))
    return list(
        PlateCapture.objects.entire()
        .filter(window, employee=activity.employee_id)
        .exclude(image="")
        .exclude(image__isnull=True)
        .order_by("event_at", "pk")
    )


def plate_captures_html(activity):
    captures = captures_for(activity)
    if not captures:
        return ""
    thumbs = format_html_join(
        "",
        '<span style="display:inline-flex;flex-direction:column;align-items:center;'
        'margin-right:8px"><a href="{0}" target="_blank" rel="noopener">'
        '<img src="{0}" alt="{1}" title="{1}" '
        'style="height:96px;width:128px;object-fit:cover;border-radius:4px"></a>'
        '<a href="{2}" style="font-size:0.75rem">{3}</a>'
        '<span class="text-amber-700" style="font-size:0.75rem">{4}</span></span>',
        (
            (
                capture.image.url,
                capture.event_at.strftime("%Y-%m-%d %H:%M:%S"),
                reverse("platecam-capture", args=[capture.pk]),
                capture.plate or _("No plate read"),
                _("Needs checking") if capture.needs_checking else "",
            )
            for capture in captures
        ),
    )
    return format_html(
        '<div class="oh-timeoff-modal__stat"><span class="oh-timeoff-modal__stat-title">'
        "{}</span><div>{}</div></div>",
        _("Plate camera"),
        thumbs,
    )
