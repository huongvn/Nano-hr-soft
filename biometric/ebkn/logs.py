"""
Recognitions: store, acknowledge, then apply to attendance (research R4).

The order matters. A log is stored first, and the terminal is acknowledged
only once it is (FR-008), so anything not stored is re-sent. Two unique
constraints make a repeated delivery a no-op (FR-009). Attendance is applied
after the acknowledgement, through the same clock_in / clock_out path and
direction options as the other brands (FR-007); ``applied`` keeps it to once.
"""

import base64
import binascii
import io
import logging

from django.apps import apps
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils.translation import gettext as _

from biometric.ebkn import codec
from biometric.ebkn.gateway import EVENT_HANDLERS, db
from biometric.models import BiometricEmployees, EbknLog, EbknTerminal

logger = logging.getLogger(__name__)

# AttendStat values in the protocol document, read in the "system" direction.
STAT_IN = {"dutyon", "overtimeon", "gooutoff", "in"}
STAT_OUT = {"dutyoff", "overtimeoff", "goouton", "out"}

# Action values that are door or alarm events, not a person checking in.
NON_ATTENDANCE_ACTIONS = {
    "tamper",
    "handlock",
    "proglock",
    "progopen",
    "progclose",
    "autorecover",
    "lockover",
    "ilgopen",
    "invalidtz",
    "verifyfail",
}


class InvalidLog(ValueError):
    """A log without a user or a readable time: nothing to store."""


def _norm(value):
    return "".join((value or "").split()).lower()


def is_attendance_action(action):
    return _norm(action) not in NON_ATTENDANCE_ACTIONS


def _resolve_employee(terminal, user_id):
    mapping = (
        BiometricEmployees.objects.filter(device_id=terminal.device_id, user_id=user_id)
        .select_related("employee_id")
        .first()
    )
    return mapping.employee_id if mapping else None


def store_log(terminal_id, message, source=EbknLog.SOURCE_LIVE):
    """
    Store one TimeLog (a codec.Message or a plain dict of protocol fields).
    Returns (log, created). Raises InvalidLog when there is nothing to store.
    """
    get = message.get
    user_id = (get("UserID") or "").strip()
    if not user_id or user_id == "0":
        raise InvalidLog("log without a user")
    try:
        punched_at = codec.parse_device_time(get("Time"))
    except codec.CodecError as error:
        raise InvalidLog(str(error)) from error

    terminal = EbknTerminal.objects.select_related("device").get(pk=terminal_id)
    log_id = (get("LogID") or "").strip()[:32]
    known = EbknLog.objects.filter(terminal=terminal).filter(
        Q(log_id=log_id) if log_id else Q(user_id=user_id, punched_at=punched_at)
    )
    existing = known.first()
    if existing is not None:
        return existing, False

    log = EbknLog(
        terminal=terminal,
        log_id=log_id,
        user_id=user_id[:100],
        punched_at=punched_at,
        verify_mode=(get("VerifyMode") or "")[:32],
        attend_stat=(get("AttendStat") or "")[:32],
        action=(get("Action") or "")[:32],
        trans_id=(get("TransID") or "")[:64],
        source=source,
        employee_id=_resolve_employee(terminal, user_id),
    )
    if not is_attendance_action(log.action):
        log.apply_error = _("Not an attendance event (%(action)s).") % {
            "action": log.action
        }
    snapshot = _snapshot(message, terminal)
    if snapshot is not None:
        stamp = punched_at.strftime("%Y%m%d%H%M%S")
        log.snapshot.save(
            f"{terminal.serial_no}-{user_id}-{stamp}.jpg", snapshot, save=False
        )
    try:
        with transaction.atomic():
            log.save()
    except IntegrityError:
        if log.snapshot:
            log.snapshot.delete(save=False)  # the copy kept is the first one
        # Delivered twice at once, or the same user/time without a LogID.
        existing = (
            EbknLog.objects.filter(
                Q(terminal=terminal, log_id=log_id)
                if log_id
                else Q(terminal=terminal, user_id=user_id, punched_at=punched_at)
            ).first()
            or EbknLog.objects.filter(
                terminal=terminal, user_id=user_id, punched_at=punched_at
            ).first()
        )
        if existing is None:
            raise
        return existing, False
    return log, True


def _snapshot(message, terminal):
    """
    The JPEG the terminal took at the recognition (FR-020), or None. A
    damaged or non-JPEG image is dropped with a warning; the log itself is
    still stored, since the recognition happened.
    """
    data = message.get("LogImage")
    if not data or (message.get("Photo") or "").strip().lower() == "no":
        return None
    try:
        raw = base64.b64decode(data, validate=False)
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as image:
            fmt = image.format
            image.verify()
        if fmt != "JPEG":
            raise ValueError(f"{fmt} image")
    except (binascii.Error, ValueError, OSError) as error:
        logger.warning(
            "EBKN %s: recognition snapshot dropped: %s", terminal.serial_no, error
        )
        return None
    return ContentFile(raw)


def _direction(log, device):
    """'in' or 'out' for this log under the device's direction option."""
    mode = device.device_direction
    if mode in ("in", "out"):
        return mode
    if mode == "system":
        stat = _norm(log.attend_stat)
        if stat in STAT_IN:
            return "in"
        if stat in STAT_OUT:
            return "out"
    # "alternate", and "system" with an unknown status: in unless the last
    # activity that day is still open (the Anviz rule).
    from django.utils import timezone

    from attendance.models import AttendanceActivity

    day = timezone.localtime(log.punched_at).date()
    last = (
        AttendanceActivity.objects.filter(
            employee_id=log.employee_id, attendance_date=day
        )
        .order_by("-in_datetime", "-out_datetime")
        .first()
    )
    if last is None or last.clock_out:
        return "in"
    return "out"


def apply_log(log_pk):
    """Apply one stored log to attendance, once. Returns True if applied."""
    if not apps.is_installed("attendance"):
        return False
    from django.utils import timezone

    from attendance.methods.utils import Request
    from attendance.views.clock_in_out import clock_in, clock_out

    with transaction.atomic():
        log = (
            EbknLog.objects.select_for_update(of=("self",))
            .select_related("terminal__device", "employee_id")
            .filter(pk=log_pk)
            .first()
        )
        if log is None or log.applied or log.employee_id is None:
            return False
        if not is_attendance_action(log.action):
            return False
        employee = log.employee_id
        if not employee.is_active or employee.employee_user_id is None:
            EbknLog.objects.filter(pk=log.pk).update(
                apply_error=_("The employee is inactive or has no user account.")
            )
            return False
        moment = timezone.localtime(log.punched_at)
        request = Request(
            user=employee.employee_user_id,
            date=moment.date(),
            time=moment.time(),
            datetime=moment,
        )
        try:
            with transaction.atomic():
                if log.terminal.device.device_direction == "first_last":
                    _apply_first_last(log, employee)
                elif _direction(log, log.terminal.device) == "in":
                    clock_in(request)
                else:
                    clock_out(request)
        except Exception as error:  # attendance rules refused it
            logger.exception("EBKN log %s not applied", log.pk)
            EbknLog.objects.filter(pk=log.pk).update(apply_error=str(error)[:2000])
            return False
        EbknLog.objects.filter(pk=log.pk).update(applied=True, apply_error="")
        return True


def _day_window(employee, moment):
    """
    (working day, window start, window end) for a recognition, by the same
    rule as attendance clock_in: on a night shift a time before 12:00 belongs
    to the previous day, and the day runs noon to noon.
    """
    from datetime import datetime, time, timedelta

    from django.utils import timezone

    from attendance.methods.utils import shift_schedule_today
    from base.models import EmployeeShiftDay

    tz = timezone.get_default_timezone()
    local = timezone.localtime(moment, tz)
    day = local.date()
    work_info = getattr(employee, "employee_work_info", None)
    shift = getattr(work_info, "shift_id", None)
    night = False
    if shift is not None:
        weekday = EmployeeShiftDay.objects.filter(
            day=day.strftime("%A").lower()
        ).first()
        if weekday is not None:
            _minimum, start, end = shift_schedule_today(day=weekday, shift=shift)
            night = start > end
    if night:
        if local.hour < 12:
            day -= timedelta(days=1)
        begin = timezone.make_aware(datetime.combine(day, time(12)), tz)
    else:
        begin = timezone.make_aware(datetime.combine(day, time.min), tz)
    return day, begin, begin + timedelta(days=1)


def _apply_first_last(log, employee):
    """
    "First in, last out" (FR-007a): the working day of this recognition gets
    one activity from its earliest to its latest recognition.

    Recomputed from the stored logs only -- they are the source of truth in
    this mode -- so the arrival order does not matter, re-running changes
    nothing, and a corrected log moves the times back. A check-in made by
    another path on that day is replaced by the logs' span.
    clock_out is not used: it updates the employee's latest attendance, which
    is the wrong record when a log for an earlier day arrives late.
    """
    from django.utils import timezone

    from attendance.methods.utils import (
        Request,
        format_time,
        overtime_calculation,
        shift_schedule_today,
    )
    from attendance.models import Attendance, AttendanceActivity
    from attendance.views.clock_in_out import clock_in, early_out, late_come
    from attendance.views.views import attendance_validate

    day, begin, end = _day_window(employee, log.punched_at)
    moments = list(
        EbknLog.objects.filter(
            employee_id=employee, punched_at__gte=begin, punched_at__lt=end
        )
        .exclude(action__iregex=r"^(" + "|".join(NON_ATTENDANCE_ACTIONS) + r")$")
        .values_list("punched_at", flat=True)
    )
    activities = list(
        AttendanceActivity.objects.filter(
            employee_id=employee, attendance_date=day
        ).order_by("in_datetime", "id")
    )
    if not moments:
        return
    first, last = min(moments), max(moments)

    if not activities:
        local = timezone.localtime(first)
        clock_in(
            Request(
                user=employee.employee_user_id,
                date=local.date(),
                time=local.time(),
                datetime=local,
            )
        )
        activities = list(
            AttendanceActivity.objects.filter(
                employee_id=employee, attendance_date=day
            ).order_by("in_datetime", "id")
        )
        if not activities:
            raise RuntimeError(_("Check-in did not create an attendance for that day."))

    activity, extra = activities[0], activities[1:]
    for other in extra:  # one span per day in this mode
        other.delete()
    attendance = Attendance.objects.get(employee_id=employee, attendance_date=day)
    shift = attendance.shift_id
    weekday = attendance.attendance_day
    start_sec = end_sec = None
    if shift is not None and weekday is not None:
        _minimum, start_sec, end_sec = shift_schedule_today(day=weekday, shift=shift)

    local_in = timezone.localtime(first)
    if activity.in_datetime != first:
        activity.in_datetime = first
        activity.clock_in = local_in.time()
        activity.clock_in_date = local_in.date()
        attendance.attendance_clock_in = local_in.time()
        attendance.attendance_clock_in_date = local_in.date()
        attendance.save()
        attendance.late_come_early_out.filter(type="late_come").delete()
        if start_sec is not None:
            late_come(
                attendance=attendance,
                start_time=start_sec,
                end_time=end_sec,
                shift=shift,
            )

    if last > first:
        local_out = timezone.localtime(last)
        activity.clock_out = local_out.time()
        activity.clock_out_date = local_out.date()
        activity.out_datetime = last
        activity.save()
        attendance.attendance_clock_out = local_out.time()
        attendance.attendance_clock_out_date = local_out.date()
        attendance.attendance_worked_hour = format_time(
            int((last - first).total_seconds())
        )
        attendance.attendance_overtime = overtime_calculation(attendance)
        attendance.attendance_validated = attendance_validate(attendance)
        attendance.save()
        attendance.late_come_early_out.filter(type="early_out").delete()
        if start_sec is not None:
            early_out(
                attendance=attendance,
                start_time=start_sec,
                end_time=end_sec,
                shift=shift,
            )
    else:
        activity.clock_out = None
        activity.clock_out_date = None
        activity.out_datetime = None
        activity.save()
        attendance.attendance_clock_out = None
        attendance.attendance_clock_out_date = None
        attendance.save()


def reapply_for(terminal_id, user_id):
    """
    After an admin maps a terminal user, attach and apply that user's
    unmatched logs, oldest first (FR-010). Returns how many were applied.
    """
    terminal = EbknTerminal.objects.get(pk=terminal_id)
    employee = _resolve_employee(terminal, user_id)
    if employee is None:
        return 0
    pending = EbknLog.objects.filter(terminal=terminal, user_id=user_id, applied=False)
    pending.update(employee_id=employee, apply_error="")
    applied = 0
    for pk in pending.order_by("punched_at").values_list("pk", flat=True):
        applied += apply_log(pk)
    return applied


def unmatched_logs():
    """Logs waiting for an administrator to map their terminal user."""
    actions = [a for a in NON_ATTENDANCE_ACTIONS]
    return (
        EbknLog.objects.filter(employee_id__isnull=True, applied=False)
        .exclude(action__iregex=r"^(" + "|".join(actions) + r")$")
        .select_related("terminal__device")
    )


async def on_timelog(gateway, conn, message):
    """TimeLog / TimeLog_v2: store, acknowledge, then apply."""
    try:
        log, _created = await db(store_log, conn.terminal_id, message)
    except InvalidLog as error:
        # Nothing a person did (door event, no user): acknowledge so the
        # terminal stops re-sending it.
        logger.info("EBKN %s: %s not stored: %s", conn.serial, message.name, error)
        log = None
    except Exception:
        logger.exception("EBKN %s: storing %s failed", conn.serial, message.name)
        await conn.send(
            codec.build_response(
                message.name, TransID=message.get("TransID"), Result="Fail"
            )
        )
        return
    await conn.send(
        codec.build_response(message.name, TransID=message.get("TransID"), Result="OK")
    )
    if log is not None and not log.applied:
        try:
            await db(apply_log, log.pk)
        except Exception:
            logger.exception("EBKN %s: applying log %s failed", conn.serial, log.pk)


EVENT_HANDLERS["TimeLog"] = on_timelog
EVENT_HANDLERS["TimeLog_v2"] = on_timelog
