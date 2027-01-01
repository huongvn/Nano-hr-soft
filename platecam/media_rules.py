"""
Who may open plate-camera files under /media/ (specs/006-plate-cameras, R8).
"""

from django.db.models import Q

CAPTURE_PREFIX = "platecam/captures/"
CROP_PREFIX = "platecam/crops/"


def capture_rule(user, path):
    from platecam.models import PlateCapture

    capture = (
        PlateCapture.objects.entire()
        .filter(Q(image=path) | Q(crop=path) | Q(more_photos__image=path))
        .select_related("employee")
        .first()
    )
    if capture is None:
        return False
    if (
        user.is_superuser
        or user.has_perm("attendance.view_attendance")
        or user.has_perm("biometric.manage_access_control")
    ):
        return True
    viewer = getattr(user, "employee_get", None)
    subject = capture.employee
    if viewer is None or subject is None:
        return False
    return viewer.pk == subject.pk or subject.get_reporting_manager() == viewer


def register():
    from base.media_access import register_path_rule

    register_path_rule(CAPTURE_PREFIX, capture_rule)
    register_path_rule(CROP_PREFIX, capture_rule)
