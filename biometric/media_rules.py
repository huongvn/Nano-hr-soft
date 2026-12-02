"""
Who may open biometric files under /media/ (registered in BiometricConfig.ready).

* Attendance face photos (Q2, FR-019): holders of
  ``biometric.manage_face_enrolment`` and the employee themselves; nobody else,
  not even the reporting manager.
* Recognition snapshots (FR-021): whoever may see the employee's attendance --
  the employee, their reporting manager, holders of
  ``attendance.view_attendance``. ``view_ebknlog`` alone is not enough.
"""

FACE_PHOTO_PREFIX = "biometric/employeefacephoto/"
SNAPSHOT_PREFIX = "biometric/ebknlog/snapshot/"


def face_photo_rule(user, path):
    from biometric.models import EmployeeFacePhoto

    holder = EmployeeFacePhoto.objects.filter(photo=path).first()
    if holder is None:
        return False
    if user.has_perm("biometric.manage_face_enrolment"):
        return True
    employee = getattr(user, "employee_get", None)
    return employee is not None and employee.pk == holder.employee_id


def snapshot_rule(user, path):
    from biometric.models import EbknLog

    log = EbknLog.objects.filter(snapshot=path).select_related("employee_id").first()
    if log is None:
        return False
    if user.has_perm("attendance.view_attendance"):
        return True
    viewer = getattr(user, "employee_get", None)
    subject = log.employee_id
    if viewer is None or subject is None:
        return False
    return viewer.pk == subject.pk or subject.get_reporting_manager() == viewer


def register():
    from base.media_access import register_path_rule

    register_path_rule(FACE_PHOTO_PREFIX, face_photo_rule)
    register_path_rule(SNAPSHOT_PREFIX, snapshot_rule)
