"""
Screens and actions for EBKN FaceID terminals (specs/002-ebkn-faceid,
contracts/ui.md): approve / block / unblock, sync time, fetch logs, the
unknown-terminals panel and the unmatched-logs list.

Every state change is POST-only, needs biometric.change_biometricdevices, and
leaves an EbknCommand row naming who did it (FR-024).
"""

from datetime import date

from django.contrib import messages
from django.db.models import Count, Max, Min
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from biometric.ebkn import commands, logs
from biometric.ebkn.wake import wake
from biometric.forms import (
    EbknFetchLogsForm,
    EbknRecalculateForm,
    EmployeeFacePhotoForm,
)
from biometric.models import (
    BiometricEmployees,
    EbknCommand,
    EbknLog,
    EbknTerminal,
    EbknUnknownAttempt,
    EbknUserState,
    EmployeeFacePhoto,
)
from employee.models import Employee
from horilla.decorators import install_required, login_required, permission_required

CHANGE = "biometric.change_biometricdevices"
MANAGE_FACES = "biometric.manage_face_enrolment"
VIEW = "biometric.view_biometricdevices"


def _terminal(device_id):
    terminal = (
        EbknTerminal.objects.select_related("device")
        .filter(device_id=device_id)
        .first()
    )
    if terminal is None:
        raise Http404(_("EBKN terminal not found."))
    return terminal


def _reload_cards():
    """Ask the device page to redraw its cards after an action."""
    response = HttpResponse(status=204)
    response["HX-Trigger"] = "ebknChanged"
    return response


STATE_ACTIONS = {
    EbknCommand.APPROVE: (EbknTerminal.STATE_APPROVED, _("Terminal approved.")),
    EbknCommand.BLOCK: (EbknTerminal.STATE_BLOCKED, _("Terminal blocked.")),
    # Unblocking does not restore trust: it waits for approval again.
    EbknCommand.UNBLOCK: (
        EbknTerminal.STATE_PENDING,
        _("Terminal unblocked; approve it to accept its recognitions."),
    ),
}


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_set_state(request, device_id, action):
    if action not in STATE_ACTIONS:
        raise Http404()
    terminal = _terminal(device_id)
    state, message = STATE_ACTIONS[action]
    previous = terminal.state
    EbknTerminal.objects.filter(pk=terminal.pk).update(
        state=state,
        state_reason="",
        connected=False if state == EbknTerminal.STATE_BLOCKED else terminal.connected,
    )
    commands.record(terminal, action, request.user, previous=previous, now=state)
    wake()  # the gateway applies it to the live socket (block closes it)
    messages.success(request, message)
    return _reload_cards()


def _command_response(request, command):
    from django.conf import settings

    context = {"command": command}
    if command.kind in (EbknCommand.READ_SETTING, EbknCommand.SET_TIME_ZONE):
        install = commands.install_offset_minutes()
        fields = (command.result or {}).get("fields", {})
        result = command.result or {}
        context.update(
            install_tz=settings.TIME_ZONE,
            install_offset=install,
            install_label=commands.format_offset(install),
            terminal_offset=fields.get("Value2"),
            terminal_label=commands.format_offset(fields.get("Value2")),
            offset_matches=str(fields.get("Value2")) == str(install),
            before_label=commands.format_offset(result.get("before")),
            after_label=commands.format_offset(result.get("after")),
        )
    return render(request, "biometric/ebkn/command_status.html", context)


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_sync_time(request, device_id):
    terminal = _terminal(device_id)
    command = commands.queue(terminal, EbknCommand.SYNC_TIME, request.user)
    return _command_response(request, command)


@login_required
@install_required
@permission_required(CHANGE)
def ebkn_time_zone(request, device_id):
    """
    FR-013a. GET reads the terminal's NTP setting (its own time zone);
    POST sets that zone to the install's TIME_ZONE and syncs the clock.
    """
    terminal = _terminal(device_id)
    if request.method == "POST":
        command = commands.queue(terminal, EbknCommand.SET_TIME_ZONE, request.user)
    else:
        command = commands.queue(
            terminal, EbknCommand.READ_SETTING, request.user, param="NTPServer"
        )
    return _command_response(request, command)


@login_required
@install_required
@permission_required(CHANGE)
def ebkn_recalculate(request, device_id):
    """
    FR-007c. Recompute first-in/last-out attendance for past days from the
    stored logs, re-evaluating late arrival and early departure against the
    current shift rules. Runs in the request: it touches the database only.
    """
    from datetime import date, timedelta

    terminal = _terminal(device_id)
    if terminal.device.device_direction != "first_last":
        return render(
            request,
            "biometric/ebkn/recalculate.html",
            {"terminal": terminal, "wrong_mode": True},
        )
    if request.method == "POST":
        if not request.user.has_perm("attendance.change_attendance"):
            return HttpResponse(status=403)
        form = EbknRecalculateForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            # Queued for the scheduler process (biometric.scheduler
            # run_ebkn_recalculations): the request returns at once and the
            # popup polls the command for progress.
            command = EbknCommand.objects.create(
                terminal=terminal,
                kind=EbknCommand.RECALCULATE,
                requested_by=request.user,
                args={
                    "begin": data["begin"].isoformat(),
                    "end": data["end"].isoformat(),
                    "use_current_shift": data["use_current_shift"],
                },
            )
            return _command_response(request, command)
    else:
        today = date.today()
        form = EbknRecalculateForm(
            initial={"begin": today - timedelta(days=6), "end": today}
        )
    return render(
        request,
        "biometric/ebkn/recalculate.html",
        {
            "terminal": terminal,
            "form": form,
            "can_change_attendance": request.user.has_perm(
                "attendance.change_attendance"
            ),
        },
    )


@login_required
@install_required
@permission_required(CHANGE)
def ebkn_fetch_logs(request, device_id):
    terminal = _terminal(device_id)
    if request.method == "POST":
        form = EbknFetchLogsForm(request.POST)
        if form.is_valid():
            command = commands.queue(
                terminal,
                EbknCommand.FETCH_LOGS,
                request.user,
                begin=form.cleaned_data["begin"].isoformat(),
                end=form.cleaned_data["end"].isoformat(),
            )
            return _command_response(request, command)
    else:
        today = date.today()
        form = EbknFetchLogsForm(initial={"begin": today, "end": today})
    return render(
        request,
        "biometric/ebkn/fetch_logs_form.html",
        {"form": form, "terminal": terminal},
    )


@login_required
@install_required
@permission_required(VIEW)
def ebkn_command_status(request, pk):
    command = (
        EbknCommand.objects.select_related("terminal__device").filter(pk=pk).first()
    )
    if command is None:
        raise Http404()
    return _command_response(request, command)


@login_required
@install_required
@permission_required(VIEW)
def ebkn_unknown_terminals(request):
    return render(
        request,
        "biometric/ebkn/unknown_terminals.html",
        {"attempts": EbknUnknownAttempt.objects.all()[:50]},
    )


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_unknown_dismiss(request, pk):
    EbknUnknownAttempt.objects.filter(pk=pk).delete()
    return ebkn_unknown_terminals(request)


@login_required
@install_required
@permission_required(VIEW)
def ebkn_unmatched_logs(request):
    """One row per terminal user who has unmatched logs (FR-010)."""
    groups = (
        logs.unmatched_logs()
        .values(
            "terminal_id", "terminal__device__name", "terminal__device_id", "user_id"
        )
        .annotate(count=Count("id"), first=Min("punched_at"), last=Max("punched_at"))
        .order_by("terminal__device__name", "user_id")
    )
    return render(
        request,
        "biometric/ebkn/unmatched_logs.html",
        {
            "groups": groups[:200],
            "employees": Employee.objects.filter(is_active=True).order_by(
                "employee_first_name", "employee_last_name"
            ),
        },
    )


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_map_user(request):
    """Map a terminal user to an employee and apply their waiting logs."""
    terminal = EbknTerminal.objects.filter(pk=request.POST.get("terminal_id")).first()
    employee = Employee.objects.filter(
        pk=request.POST.get("employee_id"), is_active=True
    ).first()
    user_id = (request.POST.get("user_id") or "").strip()
    if terminal is None or employee is None or not user_id:
        messages.error(request, _("Choose a terminal user and an employee."))
        return ebkn_unmatched_logs(request)
    mapping = BiometricEmployees.objects.filter(
        device_id=terminal.device, user_id=user_id
    ).first()
    if mapping is not None and mapping.employee_id_id != employee.pk:
        messages.error(
            request,
            _("Terminal user %(user)s is already mapped to %(employee)s.")
            % {"user": user_id, "employee": mapping.employee_id},
        )
        return ebkn_unmatched_logs(request)
    if mapping is None:
        BiometricEmployees.objects.create(
            device_id=terminal.device, user_id=user_id, employee_id=employee
        )
    applied = logs.reapply_for(terminal.pk, user_id)
    left = EbknLog.objects.filter(
        terminal=terminal, user_id=user_id, applied=False
    ).count()
    messages.success(
        request,
        _("%(employee)s mapped; %(applied)s log(s) applied to attendance.")
        % {"employee": employee, "applied": applied},
    )
    if left:
        messages.warning(
            request,
            _("%(left)s log(s) could not be applied; see their error on the log.")
            % {"left": left},
        )
    return ebkn_unmatched_logs(request)


@login_required
def ebkn_face_photo(request, employee_id):
    """
    The "Attendance face photo" section of an employee's profile (FR-019).
    Holders of manage_face_enrolment view and change it; the employee may
    view their own.
    """
    employee = Employee.objects.filter(pk=employee_id).first()
    if employee is None:
        raise Http404()
    can_manage = request.user.has_perm(MANAGE_FACES)
    own = getattr(request.user, "employee_get", None)
    if not can_manage and (own is None or own.pk != employee.pk):
        return HttpResponse(status=403)

    face_photo = EmployeeFacePhoto.objects.filter(employee=employee).first()
    form = EmployeeFacePhotoForm()
    if request.method == "POST":
        if not can_manage:
            return HttpResponse(status=403)
        if request.POST.get("action") == "remove":
            if face_photo is not None:
                face_photo.photo.delete(save=False)
                face_photo.delete()
                face_photo = None
                messages.success(request, _("Face photo removed."))
        else:
            form = EmployeeFacePhotoForm(request.POST, request.FILES)
            if form.is_valid():
                if face_photo is None:
                    face_photo = EmployeeFacePhoto(employee=employee)
                elif face_photo.photo:
                    face_photo.photo.delete(save=False)
                face_photo.photo = form.cleaned_data["photo"]
                face_photo.updated_by = request.user
                face_photo.save()
                form = EmployeeFacePhotoForm()
                messages.success(request, _("Face photo saved; terminals are updated."))

    states = (
        EbknUserState.objects.filter(
            mapping__employee_id=employee, mapping__device_id__machine_type="ebkn"
        )
        .select_related("mapping__device_id")
        .order_by("mapping__device_id__name")
    )
    return render(
        request,
        "biometric/ebkn/face_photo.html",
        {
            "employee": employee,
            "face_photo": face_photo,
            "form": form,
            "can_manage": can_manage,
            "states": states,
        },
    )


# -- employees on a terminal (T031) and import (T032) ----------------------


def propose_user_id(employee, taken):
    """
    A free numeric terminal user ID (R10): the badge ID when it is a number
    from 1 to 99999999, otherwise the next number after the highest in use.
    """
    from biometric.ebkn.sync import valid_user_id

    badge = (employee.badge_id or "").strip()
    if valid_user_id(badge) and badge not in taken:
        return badge
    numbers = [int(value) for value in taken if valid_user_id(value)]
    candidate = max(numbers, default=0) + 1
    while str(candidate) in taken:
        candidate += 1
    return str(candidate) if candidate <= 99999999 else None


def _rows(terminal):
    mappings = (
        BiometricEmployees.objects.filter(device_id=terminal.device)
        .select_related("employee_id", "ebkn_state")
        .order_by("employee_id__employee_first_name", "employee_id__employee_last_name")
    )
    queued = dict(
        terminal.user_syncs.values_list("user_id", "last_error"),
    )
    rows = []
    for mapping in mappings:
        state = getattr(mapping, "ebkn_state", None)
        rows.append(
            {
                "mapping": mapping,
                "state": state,
                "queued": mapping.user_id in queued,
                "error": queued.get(mapping.user_id, ""),
            }
        )
    return rows


@login_required
@install_required
@permission_required(VIEW)
def ebkn_terminal_employees(request, device_id):
    from base.models import Company, Department

    terminal = _terminal(device_id)
    return render(
        request,
        "biometric/ebkn/terminal_employees.html",
        {
            "terminal": terminal,
            "device": terminal.device,
            "rows": _rows(terminal),
            "employees": Employee.objects.filter(is_active=True)
            .exclude(biometricemployees__device_id=terminal.device)
            .order_by("employee_first_name", "employee_last_name"),
            "departments": Department.objects.all().order_by("department"),
            "companies": Company.objects.all().order_by("company"),
        },
    )


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_assign(request, device_id):
    """Assign employees individually or by department/company (FR-014)."""
    terminal = _terminal(device_id)
    employees = Employee.objects.filter(is_active=True)
    picked = request.POST.getlist("employee_ids")
    if picked:
        employees = employees.filter(pk__in=picked)
    elif request.POST.get("department_id"):
        employees = employees.filter(
            employee_work_info__department_id=request.POST["department_id"]
        )
    elif request.POST.get("company_id"):
        employees = employees.filter(
            employee_work_info__company_id=request.POST["company_id"]
        )
    else:
        messages.error(request, _("Choose employees, a department or a company."))
        return redirect_to_terminal(terminal)

    mapped = set(
        BiometricEmployees.objects.filter(device_id=terminal.device).values_list(
            "employee_id", flat=True
        )
    )
    taken = set(
        BiometricEmployees.objects.filter(device_id=terminal.device).values_list(
            "user_id", flat=True
        )
    )
    added = skipped = 0
    for employee in employees.order_by("pk"):
        if employee.pk in mapped:
            continue
        user_id = propose_user_id(employee, taken)
        if user_id is None:
            skipped += 1
            continue
        BiometricEmployees.objects.create(
            device_id=terminal.device, user_id=user_id, employee_id=employee
        )
        taken.add(user_id)
        added += 1
    messages.success(
        request,
        _("%(n)s employee(s) assigned; they are sent to the terminal.") % {"n": added},
    )
    if skipped:
        messages.warning(request, _("%(n)s skipped: no free user ID.") % {"n": skipped})
    return redirect_to_terminal(terminal)


def redirect_to_terminal(terminal):
    from django.shortcuts import redirect

    return redirect("ebkn-terminal-employees", device_id=terminal.device_id)


def _mapping(terminal, pk):
    mapping = BiometricEmployees.objects.filter(
        pk=pk, device_id=terminal.device
    ).first()
    if mapping is None:
        raise Http404()
    return mapping


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_resend(request, device_id, mapping_id):
    from biometric.ebkn import sync

    terminal = _terminal(device_id)
    mapping = _mapping(terminal, mapping_id)
    EbknUserState.objects.filter(mapping=mapping).update(photo_digest="", face="none")
    sync.mark_dirty(terminal, mapping.user_id, mapping.employee_id, with_photo=True)
    messages.success(request, _("Queued to send again."))
    return redirect_to_terminal(terminal)


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_unassign(request, device_id, mapping_id):
    terminal = _terminal(device_id)
    _mapping(terminal, mapping_id).delete()  # the signal queues the delete
    messages.success(request, _("Removed; the user is deleted from the terminal."))
    return redirect_to_terminal(terminal)


@login_required
@install_required
@permission_required(CHANGE)
@require_POST
def ebkn_import_users(request, device_id):
    terminal = _terminal(device_id)
    command = commands.queue(terminal, EbknCommand.IMPORT_USERS, request.user)
    return _command_response(request, command)


def _import_rows(command):
    terminal = command.terminal
    mappings = {
        m.user_id: m
        for m in BiometricEmployees.objects.filter(
            device_id=terminal.device
        ).select_related("employee_id")
    }
    mapped_employees = {m.employee_id_id for m in mappings.values()}
    by_badge = {
        e.badge_id: e
        for e in Employee.objects.filter(is_active=True).exclude(badge_id__isnull=True)
        if e.badge_id
    }
    rows = []
    for user in command.result.get("users", []):
        existing = mappings.get(user["user_id"])
        suggestion = None
        if existing is None:
            candidate = by_badge.get(user["user_id"])
            if candidate is not None and candidate.pk not in mapped_employees:
                suggestion = candidate
        rows.append({"user": user, "existing": existing, "suggestion": suggestion})
    return rows


@login_required
@install_required
@permission_required(CHANGE)
def ebkn_import_review(request, pk):
    """Confirm, row by row, which terminal user is which employee (FR-018)."""
    command = (
        EbknCommand.objects.select_related("terminal__device")
        .filter(pk=pk, kind=EbknCommand.IMPORT_USERS, status="done")
        .first()
    )
    if command is None:
        raise Http404()
    if request.method == "POST":
        known = {u["user_id"] for u in command.result.get("users", [])}
        taken = set(
            BiometricEmployees.objects.filter(
                device_id=command.terminal.device
            ).values_list("user_id", flat=True)
        )
        linked = 0
        for user_id in request.POST.getlist("confirm"):
            employee = Employee.objects.filter(
                pk=request.POST.get(f"employee_{user_id}"), is_active=True
            ).first()
            if user_id not in known or user_id in taken or employee is None:
                continue
            if BiometricEmployees.objects.filter(
                device_id=command.terminal.device, employee_id=employee
            ).exists():
                continue
            BiometricEmployees.objects.create(
                device_id=command.terminal.device, user_id=user_id, employee_id=employee
            )
            taken.add(user_id)
            linked += 1
        messages.success(request, _("%(n)s user(s) linked.") % {"n": linked})
        return redirect_to_terminal(command.terminal)
    return render(
        request,
        "biometric/ebkn/import_users.html",
        {
            "command": command,
            "rows": _import_rows(command),
            "employees": Employee.objects.filter(is_active=True).order_by(
                "employee_first_name", "employee_last_name"
            ),
        },
    )
