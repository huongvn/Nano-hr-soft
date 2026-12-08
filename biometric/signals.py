"""
Keep EBKN terminals in step with the app (FR-015).

Each change marks the affected (terminal, terminal user ID) pairs dirty; the
gateway pushes the current state. Only EBKN terminals are touched: other
brands keep their existing, manual flows.
"""

from django.db.models.signals import (
    m2m_changed,
    post_delete,
    post_save,
    pre_delete,
    pre_save,
)
from django.dispatch import receiver

from biometric.models import (
    AccessAssignment,
    AccessControlSetting,
    AccessLevel,
    AccessSchedule,
    AccessValidityOverride,
    BiometricEmployees,
    EmployeeFacePhoto,
    LiftBoard,
    LiftFloor,
)
from employee.models import Employee, EmployeeWorkInformation

PUSHED_EMPLOYEE_FIELDS = ("employee_first_name", "employee_last_name", "is_active")


def _terminal(device):
    if device is None or device.machine_type != "ebkn":
        return None
    return getattr(device, "ebkn_terminal", None)


@receiver(pre_save, sender=BiometricEmployees)
def _remember_old_user_id(sender, instance, **kwargs):
    instance._ebkn_old_user_id = (
        BiometricEmployees.objects.filter(pk=instance.pk)
        .values_list("user_id", flat=True)
        .first()
        if instance.pk
        else None
    )


@receiver(post_save, sender=BiometricEmployees)
def _mapping_saved(sender, instance, created, **kwargs):
    from biometric.ebkn import sync

    terminal = _terminal(instance.device_id)
    if terminal is None:
        return
    old = getattr(instance, "_ebkn_old_user_id", None)
    if old and old != instance.user_id:
        sync.mark_dirty(terminal, old)  # the old ID is no longer this person
    sync.mark_dirty(terminal, instance.user_id, instance.employee_id, with_photo=True)


@receiver(post_delete, sender=BiometricEmployees)
def _mapping_deleted(sender, instance, **kwargs):
    from biometric.ebkn import sync
    from biometric.models import BiometricDevices

    device = BiometricDevices.objects.filter(pk=instance.device_id_id).first()
    terminal = _terminal(device)
    if terminal is not None:
        sync.mark_dirty(terminal, instance.user_id)


@receiver(pre_save, sender=Employee)
def _remember_pushed_fields(sender, instance, **kwargs):
    instance._ebkn_before = (
        Employee.objects.filter(pk=instance.pk).values(*PUSHED_EMPLOYEE_FIELDS).first()
        if instance.pk
        else None
    )


@receiver(post_save, sender=Employee)
def _employee_saved(sender, instance, created, **kwargs):
    from biometric.ebkn import sync

    before = getattr(instance, "_ebkn_before", None)
    if created or before is None:
        return  # a new employee is on no terminal yet
    now = {field: getattr(instance, field) for field in PUSHED_EMPLOYEE_FIELDS}
    if now != before:
        sync.mark_employee(instance)


@receiver(post_save, sender=EmployeeFacePhoto)
@receiver(post_delete, sender=EmployeeFacePhoto)
def _face_photo_changed(sender, instance, **kwargs):
    from biometric.ebkn import sync

    employee = Employee.objects.filter(pk=instance.employee_id).first()
    if employee is not None:
        sync.mark_employee(employee, with_photo=True)


# -- access control (specs/004-access-control, research R3) ---------------------
#
# A change marks the terminal users whose effective access may differ; the
# gateway reads the current rules when it pushes. Pairs are computed before a
# delete (the rows are still there) and after a save.

WORK_ACCESS_FIELDS = (
    "department_id",
    "company_id",
    "date_joining",
    "contract_end_date",
)


def _mark(pairs):
    from biometric.ebkn import sync

    if pairs:
        sync.mark_many(pairs)


def _level_pairs(level, device_ids=None):
    from biometric import access

    return access.pairs_for_level(level, device_ids=device_ids)


@receiver(pre_save, sender=AccessSchedule)
def _remember_windows(sender, instance, **kwargs):
    instance._access_before = (
        AccessSchedule.objects.entire()
        .filter(pk=instance.pk)
        .values_list("windows", flat=True)
        .first()
        if instance.pk
        else None
    )


@receiver(post_save, sender=AccessSchedule)
def _schedule_saved(sender, instance, created, **kwargs):
    if created or getattr(instance, "_access_before", None) == instance.windows:
        return
    pairs = []
    for level in AccessLevel.objects.entire().filter(schedule=instance):
        pairs += _level_pairs(level)
    _mark(pairs)


@receiver(pre_save, sender=AccessLevel)
def _remember_level(sender, instance, **kwargs):
    instance._access_before = (
        AccessLevel.objects.entire()
        .filter(pk=instance.pk)
        .values_list("schedule_id", "is_active")
        .first()
        if instance.pk
        else None
    )


@receiver(post_save, sender=AccessLevel)
def _level_saved(sender, instance, created, **kwargs):
    before = getattr(instance, "_access_before", None)
    if created or before == (instance.schedule_id, instance.is_active):
        return
    _mark(_level_pairs(instance))


@receiver(pre_delete, sender=AccessLevel)
def _level_deleting(sender, instance, **kwargs):
    _mark(_level_pairs(instance))
    _mark_level_lift(instance)


@receiver(m2m_changed, sender=AccessLevel.devices.through)
def _level_devices_changed(sender, instance, action, pk_set, **kwargs):
    if not isinstance(instance, AccessLevel):
        return
    if action in ("post_add", "pre_remove"):
        _mark(_level_pairs(instance, device_ids=list(pk_set or [])))
    elif action == "pre_clear":
        _mark(_level_pairs(instance))


def _assignment_pairs(assignment):
    from biometric import access

    return access.pairs_for_level(assignment.level, assignments=[assignment])


@receiver(post_save, sender=AccessAssignment)
def _assignment_saved(sender, instance, **kwargs):
    _mark(_assignment_pairs(instance))
    _mark_level_lift(instance.level, assignments=[instance])


@receiver(pre_delete, sender=AccessAssignment)
def _assignment_deleting(sender, instance, **kwargs):
    _mark(_assignment_pairs(instance))
    _mark_level_lift(instance.level, assignments=[instance])


@receiver(pre_save, sender=EmployeeWorkInformation)
def _remember_work_access(sender, instance, **kwargs):
    instance._access_before = (
        EmployeeWorkInformation.objects.filter(pk=instance.pk)
        .values(*WORK_ACCESS_FIELDS)
        .first()
        if instance.pk
        else None
    )


@receiver(post_save, sender=EmployeeWorkInformation)
def _work_saved(sender, instance, created, **kwargs):
    from biometric import access

    before = getattr(instance, "_access_before", None)
    # .values() gives raw ids; compare against the attnames, not the objects.
    now = {
        field: getattr(instance, sender._meta.get_field(field).attname)
        for field in WORK_ACCESS_FIELDS
    }
    if created or before == now:
        return
    employee = Employee.objects.entire().filter(pk=instance.employee_id_id).first()
    if employee is not None:
        _mark(access.pairs_for_employee(employee))


@receiver(post_save, sender=AccessValidityOverride)
@receiver(post_delete, sender=AccessValidityOverride)
def _override_changed(sender, instance, **kwargs):
    from biometric import access

    employee = Employee.objects.entire().filter(pk=instance.employee_id).first()
    if employee is not None:
        _mark(access.pairs_for_employee(employee))


@receiver(pre_save, sender=AccessControlSetting)
def _remember_setting(sender, instance, **kwargs):
    instance._access_before = (
        AccessControlSetting.objects.entire()
        .filter(pk=instance.pk)
        .values_list("validity_enabled", flat=True)
        .first()
        if instance.pk
        else False
    )


@receiver(post_save, sender=AccessControlSetting)
def _setting_saved(sender, instance, **kwargs):
    from biometric import access

    if bool(getattr(instance, "_access_before", False)) == instance.validity_enabled:
        return
    _mark(
        access.pairs_for_mappings(
            access.ebkn_mappings(company_id=instance.company_id_id)
        )
    )


# -- lift floors (specs/005-cgw-lift-gateway) -------------------------------------------


def _mark_level_lift(level, assignments=None, boards=None):
    from biometric.cgw import lift_sync

    lift_sync.mark_level(level, assignments=assignments, boards=boards)


@receiver(m2m_changed, sender=AccessLevel.floors.through)
def _level_floors_changed(sender, instance, action, pk_set, **kwargs):
    if not isinstance(instance, AccessLevel):
        return
    if action in ("post_add", "post_remove"):
        boards = (
            LiftBoard.objects.entire().filter(floors__pk__in=pk_set or []).distinct()
        )
        _mark_level_lift(instance, boards=list(boards))
    elif action == "pre_clear":
        _mark_level_lift(instance)


@receiver(post_save, sender=LiftFloor)
@receiver(pre_delete, sender=LiftFloor)
def _floor_changed(sender, instance, **kwargs):
    # A deleted floor leaves its levels through a cascade that sends no
    # m2m signal: mark the people of every level that used it.
    for level in AccessLevel.objects.entire().filter(floors=instance):
        _mark_level_lift(level, boards=[instance.board])
