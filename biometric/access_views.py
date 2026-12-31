"""
Access Control screens (specs/004-access-control, contracts/ui.md).

Every write needs ``biometric.manage_access_control`` and is a POST; the
employee access view needs ``biometric.view_biometricdevices``. Querysets go
through the company-scoped managers, so choices stay within the companies the
user has selected.
"""

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from base.models import Company
from biometric import access
from biometric.access_forms import LevelForm, OverrideForm, ScheduleForm
from biometric.access_windows import DAYS, day_name, format_minute
from biometric.models import (
    AccessControlSetting,
    AccessLevel,
    AccessSchedule,
    AccessValidityOverride,
    EbknAccessZone,
    EbknTerminal,
    EbknUserSync,
)
from employee.models import Employee
from horilla.decorators import (
    any_permission_required,
    install_required,
    login_required,
    permission_required,
)

MANAGE = "biometric.manage_access_control"
VIEW = "biometric.view_biometricdevices"
TABS = ("schedules", "levels", "validity")


def week_strip(windows):
    """[(short day, 'HH:MM–HH:MM, …' or '')] Monday first, for list rows."""
    return [
        (
            day_name(day)[:3],
            ", ".join(
                f"{format_minute(s)}–{format_minute(e)}"
                for s, e in windows.get(str(day), [])
            ),
        )
        for day in DAYS
    ]


def terminal_access_status(terminal):
    """Waiting rows and the last failure on one terminal (FR-014)."""
    rows = EbknUserSync.objects.filter(terminal=terminal)
    failed = rows.exclude(last_error="").filter(attempts__gt=0).first()
    zone_error = (
        EbknAccessZone.objects.filter(terminal=terminal)
        .exclude(last_error="")
        .values_list("last_error", flat=True)
        .first()
    )
    return {
        "waiting": rows.count(),
        "failed": (failed.last_error if failed else "") or (zone_error or ""),
    }


def _companies_settings():
    settings = {
        s.company_id_id: s
        for s in AccessControlSetting.objects.entire().select_related("company_id")
    }
    return [
        {
            "company": company,
            "enabled": bool(
                settings.get(company.pk) and settings[company.pk].validity_enabled
            ),
        }
        for company in Company.objects.all().order_by("company")
    ]


@login_required
@install_required
@any_permission_required([MANAGE, VIEW])
def access_control(request, tab=None):
    # Each step has its own path (submenu links drop query strings); ?tab=
    # still works for old links.
    if tab not in TABS:
        tab = request.GET.get("tab") if request.GET.get("tab") in TABS else "schedules"
    context = {
        "tab": tab,
        "can_manage": request.user.has_perm(MANAGE),
        "steps": setup_steps(tab),
    }
    if tab == "schedules":
        context["schedules"] = [
            {
                "schedule": s,
                "strip": week_strip(s.windows),
                "levels": list(s.levels.all()),
            }
            for s in AccessSchedule.objects.all().prefetch_related("levels")
        ]
    elif tab == "levels":
        levels = (
            AccessLevel.objects.all()
            .select_related("schedule")
            .prefetch_related("devices__ebkn_terminal")
            .annotate(
                n_employees=Count(
                    "assignments", filter=Q(assignments__employee__isnull=False)
                ),
                n_departments=Count(
                    "assignments", filter=Q(assignments__department__isnull=False)
                ),
                n_companies=Count(
                    "assignments", filter=Q(assignments__company__isnull=False)
                ),
            )
        )
        rows = []
        for level in levels:
            terminals = []
            for device in level.devices.all():
                terminal = getattr(device, "ebkn_terminal", None)
                status = terminal_access_status(terminal) if terminal else None
                terminals.append({"device": device, "status": status})
            rows.append({"level": level, "terminals": terminals})
        context["levels"] = rows
    else:
        context["companies"] = _companies_settings()
    context["employees"] = Employee.objects.filter(is_active=True).order_by(
        "employee_first_name", "employee_last_name"
    )
    return render(request, "biometric/access/index.html", context)


def setup_steps(current):
    """The 1 -> 2 -> 3 stepper above the Access Control page (T046)."""
    done = {
        "schedules": AccessSchedule.objects.exists(),
        "levels": AccessLevel.objects.exists(),
        "validity": AccessControlSetting.objects.filter(validity_enabled=True).exists(),
    }
    items = [
        ("schedules", _("Schedules"), _("Weekly time windows")),
        ("levels", _("Access levels"), _("Terminals + schedule, given to people")),
        ("validity", _("Validity dates"), _("Optional: employment dates")),
    ]
    return [
        {
            "num": n,
            "key": key,
            "title": title,
            "hint": hint,
            "href": reverse(f"access-{key}"),
            "state": "current" if key == current else ("done" if done[key] else "todo"),
        }
        for n, (key, title, hint) in enumerate(items, 1)
    ]


def _back(tab):
    return redirect(f"access-{tab}")


# -- schedules -------------------------------------------------------------------


@login_required
@install_required
@permission_required(MANAGE)
def access_schedule_form(request, pk=None):
    schedule = get_object_or_404(AccessSchedule, pk=pk) if pk else None
    form = ScheduleForm(request.POST or None, instance=schedule)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Schedule saved."))
        return _back("schedules")
    return render(
        request,
        "biometric/access/schedule_form.html",
        {
            "form": form,
            "schedule": schedule,
            "levels": list(schedule.levels.all()) if schedule else [],
        },
    )


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def access_schedule_delete(request, pk):
    schedule = get_object_or_404(AccessSchedule, pk=pk)
    levels = list(AccessLevel.objects.entire().filter(schedule=schedule))
    if levels:
        messages.error(
            request,
            _("This schedule is used by: %(levels)s. Change those levels first.")
            % {"levels": ", ".join(level.name for level in levels)},
        )
    else:
        schedule.delete()
        messages.success(request, _("Schedule deleted."))
    return _back("schedules")


# -- levels ------------------------------------------------------------------------


@login_required
@install_required
@permission_required(MANAGE)
def access_level_form(request, pk=None):
    level = get_object_or_404(AccessLevel, pk=pk) if pk else None
    form = LevelForm(request.POST or None, instance=level)
    if request.method == "POST" and form.is_valid():
        if form.save_checked() is not None:
            messages.success(request, _("Access level saved."))
            return _back("levels")
    assignments = list(level.assignments.all()) if level else []
    # For the Review step: each schedule's week, shown before saving (T046).
    schedule_weeks = {
        str(s.pk): week_strip(s.windows) for s in AccessSchedule.objects.all()
    }
    return render(
        request,
        "biometric/access/level_form.html",
        {
            "form": form,
            "level": level,
            "assignments": assignments,
            "schedule_weeks": schedule_weeks,
            "direct_floors": _direct_floors(),
            "start_step": _level_error_step(form),
        },
    )


def _direct_floors():
    """Floors of direct-mode lifts, for the wizard's warning (005, D32)."""
    from biometric.models import LiftFloor

    return {
        str(f.pk): {"board": str(f.board), "lobby": f.is_lobby}
        for f in LiftFloor.objects.select_related("board").filter(
            board__state="approved", board__gateway__lift_mode="direct"
        )
    }


def _level_error_step(form):
    """The wizard step that holds the first error, so it opens there."""
    if not form.is_bound:
        return 1
    if form.problems:
        return 4
    if any(f in form.errors for f in ("name", "company_id", "schedule")):
        return 1
    if "devices" in form.errors or "floors" in form.errors:
        return 2
    if any(f in form.errors for f in ("employees", "departments", "companies")):
        return 3
    return 4 if form.errors else 1


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def access_level_delete(request, pk):
    level = get_object_or_404(AccessLevel, pk=pk)
    with transaction.atomic():
        level.delete()
    messages.success(request, _("Access level deleted."))
    return _back("levels")


# -- validity dates ------------------------------------------------------------------


@login_required
@install_required
@permission_required(MANAGE)
def access_validity_review(request, company_id):
    company = get_object_or_404(Company, pk=company_id)
    return render(
        request,
        "biometric/access/validity_review.html",
        {"company": company, "rows": access.review_list(company)},
    )


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def access_validity_switch(request):
    company = get_object_or_404(Company, pk=request.POST.get("company_id"))
    turn_on = request.POST.get("on") == "1"
    setting = AccessControlSetting.objects.entire().filter(company_id=company).first()
    if setting is None:
        setting = AccessControlSetting(company_id=company)
    setting.validity_enabled = turn_on
    setting.save()
    if turn_on:
        messages.success(
            request,
            _("Validity dates are on for %(company)s. The terminals are being updated.")
            % {"company": company},
        )
    else:
        messages.success(
            request,
            _("Validity dates are off for %(company)s.") % {"company": company},
        )
    return _back("validity")


@login_required
@install_required
@permission_required(MANAGE)
def access_override(request, employee_id):
    employee = get_object_or_404(Employee, pk=employee_id)
    override = AccessValidityOverride.objects.entire().filter(employee=employee).first()
    if request.method == "POST" and request.POST.get("remove"):
        if override is not None:
            override.delete()
        messages.success(request, _("Override removed."))
        return redirect("access-employee", employee_id=employee.pk)
    form = OverrideForm(request.POST or None, instance=override)
    if request.method == "POST" and form.is_valid():
        form.instance.employee = employee
        form.save()
        messages.success(request, _("Validity dates saved."))
        return redirect("access-employee", employee_id=employee.pk)
    _from, _to, _source, work_from, work_to = access.dates_for(employee)
    return render(
        request,
        "biometric/access/override_form.html",
        {
            "form": form,
            "employee": employee,
            "override": override,
            "work_from": work_from,
            "work_to": work_to,
        },
    )


# -- employee access view (FR-016) -----------------------------------------------------


@login_required
@install_required
@permission_required(VIEW)
def access_employee(request, employee_id):
    employee = get_object_or_404(Employee, pk=employee_id)
    rows = access.describe(employee)
    for row in rows:
        row.levels_display = [
            {"level": level, "source": source} for level, source in row.levels
        ]
    valid_from, valid_to, source, work_from, work_to = access.dates_for(employee)
    current = access.validity(employee)
    return render(
        request,
        "biometric/access/employee_access.html",
        {
            "employee": employee,
            "rows": rows,
            "validity": current,
            "dates": {"from": valid_from, "to": valid_to, "source": source},
            "status_today": access.status_today(employee),
            "can_manage": request.user.has_perm(MANAGE),
            "lift_rows": access.describe_lift(employee),
            "can_view_devices": request.user.has_perm(VIEW),
        },
    )


@login_required
@install_required
@any_permission_required([MANAGE, VIEW])
def access_employee_search(request):
    employee_id = (request.GET.get("employee") or "").strip()
    if not employee_id.isdigit():
        messages.info(request, _("Choose an employee first."))
        return redirect("access-control")
    return redirect("access-employee", employee_id=int(employee_id))


def terminal_card_status(terminal):
    """Used by the 002 terminal card: the access line (FR-014)."""
    if not isinstance(terminal, EbknTerminal):
        return None
    return terminal_access_status(terminal)
