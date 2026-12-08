"""
Gateways screens (specs/005-cgw-lift-gateway, contracts/ui.md).

Viewing needs ``biometric.view_biometricdevices``; every change needs
``biometric.manage_access_control`` (004), is a POST, and is recorded as a
CgwCommand (who and when).
"""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy
from django.views.decorators.http import require_POST

from base.models import Company
from biometric.cgw.session import valid_serial
from biometric.models import (
    CgwCommand,
    CgwGateway,
    EbknTerminal,
    EbknUnknownAttempt,
    GwAlert,
    LiftBoard,
)
from horilla.decorators import install_required, login_required, permission_required

MANAGE = "biometric.manage_access_control"
VIEW = "biometric.view_biometricdevices"
STATE_ACTIONS = {
    "approve": ("approved", ("pending", "blocked")),
    "block": ("blocked", ("pending", "approved")),
    "unblock": ("approved", ("blocked",)),
}


def _record(gateway, kind, user, **result):
    return CgwCommand.objects.create(
        gateway=gateway,
        kind=kind,
        args=result,
        status="done",
        result=result,
        requested_by=user,
        finished_at=timezone.now(),
    )


def _wake():
    from biometric.ebkn.wake import wake

    wake()


@login_required
@install_required
@permission_required(VIEW)
def cgw_gateways(request):
    gateways = CgwGateway.objects.all().prefetch_related("fid_terminals", "lift_boards")
    rows = []
    for gw in gateways:
        rows.append(
            {
                "gateway": gw,
                "open_alerts": gw.alerts.filter(acknowledged_at__isnull=True).count(),
                "devices": len(gw.fid_terminals.all()) + len(gw.lift_boards.all()),
            }
        )
    unknown = EbknUnknownAttempt.objects.filter(terminal_type="CGW").order_by(
        "-last_seen"
    )
    return render(
        request,
        "biometric/cgw/gateways.html",
        {
            "rows": rows,
            "unknown": unknown,
            "companies": Company.objects.all().order_by("company"),
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_gateway_add(request):
    serial = (request.POST.get("serial") or "").strip().upper()
    if not valid_serial(serial):
        messages.error(
            request, _("A gateway serial looks like CGW- followed by 12 hex digits.")
        )
        return redirect("cgw-gateways")
    company = Company.objects.filter(pk=request.POST.get("company_id") or None).first()
    gw, created = CgwGateway.objects.entire().get_or_create(
        serial=serial, defaults={"name": serial, "company_id": company}
    )
    EbknUnknownAttempt.objects.filter(serial_no=serial).delete()
    if created:
        # Who added it is in the auditlog history of the gateway.
        messages.success(
            request,
            _("Gateway %(serial)s added. Approve it once it connects.")
            % {"serial": serial},
        )
    return redirect("cgw-gateway", pk=gw.pk)


@login_required
@install_required
@permission_required(VIEW)
def cgw_gateway(request, pk):
    gw = get_object_or_404(CgwGateway, pk=pk)
    return render(
        request,
        "biometric/cgw/gateway.html",
        {
            "gw": gw,
            "fids": EbknTerminal.objects.filter(gateway=gw).select_related("device"),
            "boards": LiftBoard.objects.entire().filter(gateway=gw),
            "alerts": GwAlert.objects.filter(gateway=gw, acknowledged_at__isnull=True),
            "history": CgwCommand.objects.filter(gateway=gw)[:20],
            "status_rows": status_rows(gw.status),
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


STATUS_LABELS = [
    ("IP", _("IP address")),
    ("RSSI", _("Wi-Fi signal (dBm)")),
    ("HeapMin", _("Lowest free memory (bytes)")),
    ("QueuePending", _("Messages waiting to send")),
    ("Tls", _("Secure connection")),
    ("Sntp", _("Clock sync")),
    ("ClockSkewS", _("Clock difference (s)")),
    ("LiftTrigger", _("Lift trigger")),
    ("LiftMode", _("Lift mode")),
    ("FidOnline", _("FaceID online")),
    ("LiftOnline", _("Lift online")),
    ("MirrorUsers", _("People in the gateway's copy")),
    ("TimeModel", _("Board time model")),
    ("UptimeS", _("Uptime (s)")),
]


def status_rows(status):
    return [
        (label, status[key]) for key, label in STATUS_LABELS if key in (status or {})
    ]


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_gateway_state(request, pk, action):
    gw = get_object_or_404(CgwGateway, pk=pk)
    if action not in STATE_ACTIONS:
        raise Http404
    new_state, allowed = STATE_ACTIONS[action]
    if gw.state in allowed:
        CgwGateway.objects.entire().filter(pk=gw.pk).update(
            state=new_state, state_reason=""
        )
        _record(gw, action, request.user, before=gw.state, after=new_state)
        _wake()
        gw.refresh_from_db()
        messages.success(
            request,
            _("Gateway %(serial)s: %(state)s.")
            % {"serial": gw.serial, "state": gw.get_state_display()},
        )
    return redirect("cgw-gateway", pk=gw.pk)


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_child_state(request, pk, kind, child_pk, action):
    gw = get_object_or_404(CgwGateway, pk=pk)
    if action not in STATE_ACTIONS or kind not in ("fid", "lift"):
        raise Http404
    new_state, allowed = STATE_ACTIONS[action]
    if kind == "fid":
        child = get_object_or_404(EbknTerminal, pk=child_pk, gateway=gw)
        serial, model = child.serial_no, EbknTerminal.objects
    else:
        child = get_object_or_404(LiftBoard.objects.entire(), pk=child_pk, gateway=gw)
        serial, model = child.serial, LiftBoard.objects.entire()
    if child.state in allowed:
        model.filter(pk=child.pk).update(state=new_state)
        if kind == "lift" and new_state == "approved":
            # A newly trusted board gets everyone's floors (US3).
            from biometric.cgw.lift_sync import mark_board

            child.refresh_from_db()
            mark_board(child)
        _record(
            gw,
            f"{action}_child",
            request.user,
            device=serial,
            device_kind=kind,
            after=new_state,
        )
        _wake()
        messages.success(request, _("%(serial)s: done.") % {"serial": serial})
    return redirect("cgw-gateway", pk=gw.pk)


# -- lift board (US3) ---------------------------------------------------------------------


def _board_context(request, board, floor_formset=None):
    from biometric import access
    from biometric.access_forms import FloorFormSet

    if floor_formset is None:
        floor_formset = FloorFormSet(
            initial=[
                {"door_id": f.door_id, "name": f.name, "is_lobby": f.is_lobby}
                for f in board.floors.all()
            ]
        )
    return {
        "board": board,
        "gw": board.gateway,
        "floor_formset": floor_formset,
        "people": (
            access.describe_lift_board(board) if board.state == "approved" else []
        ),
        "can_manage": request.user.has_perm(MANAGE),
    }


@login_required
@install_required
@permission_required(VIEW)
def cgw_board(request, pk):
    board = get_object_or_404(LiftBoard.objects.select_related("gateway"), pk=pk)
    return render(request, "biometric/cgw/board.html", _board_context(request, board))


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_board_floors(request, pk):
    from biometric.access_forms import FloorFormSet

    board = get_object_or_404(LiftBoard.objects.select_related("gateway"), pk=pk)
    formset = FloorFormSet(request.POST)
    if formset.is_valid():
        formset.save(board)
        messages.success(request, _("Floors saved."))
        return redirect("cgw-board", pk=board.pk)
    return render(
        request, "biometric/cgw/board.html", _board_context(request, board, formset)
    )


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_board_resend(request, pk):
    from biometric.cgw import lift_sync

    board = get_object_or_404(LiftBoard.objects.select_related("gateway"), pk=pk)
    user_id = (request.POST.get("user_id") or "").strip()
    if user_id:
        from biometric import access

        employee = access.lift_people(board).get(user_id)
        lift_sync.mark_lift([(board, user_id, employee)])
    else:
        lift_sync.mark_board(board)
    messages.success(request, _("Queued for the lift."))
    return redirect("cgw-board", pk=board.pk)


# -- lift history (US4, contracts/ui.md) -------------------------------------------------

REASON_TEXT = {
    "multiple_floors": _lazy("Several floors in direct mode"),
    "no_access": _lazy("No floor access"),
    "expired": _lazy("Outside validity dates"),
    "outside_schedule": _lazy("Outside access hours"),
    "board_no_log": _lazy("Board did not confirm"),
    "board_error": _lazy("Board error"),
    "pass_times": _lazy("No passes left"),
    "group_forbidden": _lazy("Time group forbids"),
    "holiday": _lazy("Holiday"),
    "no_clock": _lazy("Clock not synchronised"),
    "time_model_missing": _lazy("Time model missing"),
    "not_face": _lazy("Not a face recognition"),
}
ALARM_TEXT = {
    80: _lazy("Unknown card or face"),
    83: _lazy("Fire alarm"),
    95: _lazy("Alarm"),
}
TRIGGER_TEXT = {"wiegand": _lazy("Face"), "remote_open": _lazy("Remote open")}
RESULTS = ["OK", "Denied", "Unknown", "Fail"]
HISTORY_PAGE = 50


def _date_param(request, name):
    from datetime import date

    try:
        return date.fromisoformat((request.GET.get(name) or "").strip())
    except ValueError:
        return None


@login_required
@install_required
@permission_required(VIEW)
def cgw_board_history(request, pk):
    """The history of one lift controller (Gateway → Lift controller)."""
    from datetime import datetime, time, timedelta

    from django.core.paginator import Paginator

    from biometric.models import LiftEvent, LiftFloor
    from employee.models import Employee

    board = get_object_or_404(LiftBoard.objects.select_related("gateway"), pk=pk)
    events = LiftEvent.objects.filter(board=board).select_related("employee")
    filters = {
        k: (request.GET.get(k) or "").strip()
        for k in ("employee", "floor", "result", "date_from", "date_to")
    }
    tz = timezone.get_current_timezone()
    date_from = _date_param(request, "date_from")
    date_to = _date_param(request, "date_to")
    if date_from:
        events = events.filter(time__gte=datetime.combine(date_from, time.min, tz))
    if date_to:
        end = datetime.combine(date_to + timedelta(days=1), time.min, tz)
        events = events.filter(time__lt=end)
    if filters["employee"].isdigit():
        events = events.filter(employee_id=int(filters["employee"]))
    floors = LiftFloor.objects.filter(board=board)
    if filters["floor"].isdigit():
        floor = floors.filter(pk=int(filters["floor"])).first()
        events = (
            events.filter(floors__contains=[floor.door_id]) if floor else events.none()
        )
    if filters["result"] == "alarm":
        events = events.filter(alarm_code__in=list(ALARM_TEXT))
    elif filters["result"] in RESULTS:
        events = events.filter(result=filters["result"])

    page = Paginator(events.order_by("-time", "-pk"), HISTORY_PAGE).get_page(
        request.GET.get("page")
    )
    names = {f.door_id: f.name for f in floors}
    for event in page:
        event.floor_names = [names.get(d, str(d)) for d in event.floors]
        event.reason_text = REASON_TEXT.get(event.reason, event.reason)
        event.alarm_text = ALARM_TEXT.get(event.alarm_code, "")
        event.trigger_text = TRIGGER_TEXT.get(event.trigger, event.trigger)
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "biometric/cgw/history.html",
        {
            "board": board,
            "gw": board.gateway,
            "page": page,
            "filters": filters,
            "query": query.urlencode(),
            "floors": floors,
            "employees": Employee.objects.filter(
                pk__in=LiftEvent.objects.filter(board=board)
                .exclude(employee=None)
                .values("employee")
            ).order_by("employee_first_name", "employee_last_name"),
            "results": RESULTS,
        },
    )
