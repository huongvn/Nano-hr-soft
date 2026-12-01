"""
Keep EBKN terminals in step with the app (FR-015).

Each change marks the affected (terminal, terminal user ID) pairs dirty; the
gateway pushes the current state. Only EBKN terminals are touched: other
brands keep their existing, manual flows.
"""

from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from biometric.models import BiometricEmployees, EmployeeFacePhoto
from employee.models import Employee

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
