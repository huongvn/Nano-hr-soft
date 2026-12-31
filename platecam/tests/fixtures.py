"""Builders for the plate-camera tests (specs/006-plate-cameras)."""

import io
import shutil
import tempfile
from datetime import datetime, time

from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from biometric.models import BiometricDevices, EbknLog, EbknTerminal
from horilla.testkit.factories import make_company, make_employee, make_user
from platecam.models import CameraPairing, PlateCamera, PlateVehicle

VIEW_PERM = ("attendance", "view_attendance")
MANAGE_PERM = ("biometric", "manage_access_control")


def temp_media(test):
    root = tempfile.mkdtemp(prefix="platecam-media-")
    test.addCleanup(shutil.rmtree, root, ignore_errors=True)
    override = override_settings(
        MEDIA_ROOT=root,
        TIME_ZONE="Asia/Ho_Chi_Minh",
        HORILLA_PLATE_CAPTURE_WINDOW=120,
        HORILLA_PLATE_OCR_MIN_CONFIDENCE=0.7,
        HORILLA_PLATE_RETENTION_DAYS=90,
    )
    override.enable()
    test.addCleanup(override.disable)
    return root


def grant(user, app_label, codename):
    user.user_permissions.add(
        Permission.objects.get(content_type__app_label=app_label, codename=codename)
    )
    return user


def make_role_user(name, company, *perms):
    user = make_user(name)
    make_employee(company=company, email=f"{name}@platecam.test", user=user)
    for app_label, codename in perms:
        grant(user, app_label, codename)
    return user


def make_terminal(serial="FID-1", company=None, direction="system", state="approved"):
    device = BiometricDevices.objects.create(
        name=f"{serial} device",
        machine_type="ebkn",
        device_direction=direction,
        company_id=company,
    )
    return EbknTerminal.objects.create(
        device=device,
        serial_no=serial,
        state=state,
        terminal_type="F500",
    )


def make_camera(name="Gate camera", company=None, **overrides):
    defaults = {
        "company_id": company,
        "mode": "http",
        "address": "http://camera.local/snapshot.jpg",
        "username": "cam",
        "password": "secret",
    }
    defaults.update(overrides)
    return PlateCamera.objects.create(name=name, **defaults)


def make_pairing(camera, terminal, event_kind="recognition", **overrides):
    return CameraPairing.objects.create(
        camera=camera, terminal=terminal, event_kind=event_kind, **overrides
    )


def make_vehicle(company, plate="30A-123.45", employee=None, **overrides):
    return PlateVehicle.objects.create(
        company_id=company, plate=plate, employee=employee, **overrides
    )


def make_log(
    terminal,
    user_id="1001",
    when=None,
    action="FACE",
    attend_stat="Duty On",
    log_id=None,
    employee=None,
):
    when = when or timezone.now()
    return EbknLog.objects.create(
        terminal=terminal,
        log_id=log_id or f"{user_id}-{timezone.localtime(when).strftime('%H%M%S%f')}",
        user_id=str(user_id),
        punched_at=when,
        action=action,
        attend_stat=attend_stat,
        employee_id=employee,
    )


def local_time(hour, minute=0, day=31):
    tz = timezone.get_default_timezone()
    return timezone.make_aware(datetime(2026, 12, day, hour, minute), tz)


def jpeg_bytes(color=(120, 140, 160), size=(160, 120)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "JPEG")
    return buffer.getvalue()


def png_bytes(color=(10, 20, 30), size=(80, 60)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    return buffer.getvalue()


def make_world(prefix="pc"):
    company = make_company(f"{prefix.upper()} Motors Ltd")
    terminal = make_terminal(f"{prefix}-FID-1", company=company)
    camera = make_camera("Gate camera", company)
    manager = make_role_user(f"{prefix}mgr", company, VIEW_PERM, MANAGE_PERM)
    viewer = make_role_user(f"{prefix}view", company, VIEW_PERM)
    return company, terminal, camera, manager, viewer


__all__ = [
    "MANAGE_PERM",
    "VIEW_PERM",
    "jpeg_bytes",
    "local_time",
    "make_camera",
    "make_log",
    "make_pairing",
    "make_role_user",
    "make_terminal",
    "make_vehicle",
    "make_world",
    "png_bytes",
    "temp_media",
    "time",
]
