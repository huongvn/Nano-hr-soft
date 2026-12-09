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
    return render(request, "biometric/cgw/gateway.html", _gateway_context(request, gw))


def _gateway_context(request, gw, config_form=None):
    from biometric.access_forms import GwConfigForm

    alerts = GwAlert.objects.filter(gateway=gw, acknowledged_at__isnull=True)
    for alert in alerts:
        alert.text = ALERT_TEXT.get(alert.code, alert.code)
    return {
        "gw": gw,
        "fids": EbknTerminal.objects.filter(gateway=gw).select_related("device"),
        "boards": LiftBoard.objects.entire().filter(gateway=gw),
        "alerts": alerts,
        "history": CgwCommand.objects.filter(gateway=gw)[:20],
        "status_rows": status_rows(gw.status),
        "config_form": config_form or GwConfigForm.from_status(gw.status),
        "can_manage": request.user.has_perm(MANAGE),
    }


ALERT_TEXT = {
    "MirrorMismatch": _lazy("Board permissions differ from the gateway's copy"),
    "TimeModelMissing": _lazy("Board time model missing"),
    "CallbackUrlChanged": _lazy("Board callback was changed and reset"),
    "ClockNotSynced": _lazy("Gateway clock not synchronised"),
    "QueueNearFull": _lazy("Gateway queue nearly full"),
    "CrossCheck": _lazy("Cross-check difference"),
    "FidOffline": _lazy("FaceID terminal offline"),
    "BoardPasswordMismatch": _lazy(
        "Board password mismatch: fix it in the gateway portal"
    ),
}


STATUS_LABELS = [
    ("IP", _("IP address")),
    ("RSSI", _("Wi-Fi signal (dBm)")),
    ("HeapMin", _("Lowest free memory (bytes)")),
    ("PsramFree", _("Free PSRAM (bytes)")),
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


# -- gateway monitoring and control (US5, contracts/ui.md) ----------------------------------


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_gateway_status(request, pk):
    """Ask the gateway for a fresh status; the answer updates the status tiles."""
    from biometric.cgw import commands

    gw = get_object_or_404(CgwGateway, pk=pk)
    commands.queue(gw, CgwCommand.GET_STATUS, request.user)
    messages.success(
        request, _("Status requested. The tiles update when the gateway answers.")
    )
    return redirect("cgw-gateway", pk=pk)


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_gateway_settings(request, pk):
    """Save the lift settings; only fields the user changed are sent (§5.5)."""
    from biometric.access_forms import GwConfigForm
    from biometric.cgw import commands

    gw = get_object_or_404(CgwGateway, pk=pk)
    form = GwConfigForm(request.POST)
    if not form.is_valid():
        return render(
            request,
            "biometric/cgw/gateway.html",
            _gateway_context(request, gw, config_form=form),
        )
    changes = form.changes(gw.status)
    if changes:
        commands.queue(gw, CgwCommand.SET_CONFIG, request.user, changes=changes)
        messages.success(request, _("Lift settings queued for the gateway."))
    else:
        messages.info(request, _("Nothing changed."))
    return redirect("cgw-gateway", pk=pk)


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_gateway_reboot(request, pk):
    """Restart needs an explicit confirmation (FR-017)."""
    from biometric.cgw import commands

    gw = get_object_or_404(CgwGateway, pk=pk)
    if not request.POST.get("confirm"):
        messages.error(request, _("Confirm the restart before sending it."))
        return redirect("cgw-gateway", pk=pk)
    commands.queue(gw, CgwCommand.REBOOT, request.user)
    messages.success(request, _("Restart requested."))
    return redirect("cgw-gateway", pk=pk)


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_gateway_alert_ack(request, pk, alert_pk):
    """An administrator closes an alert; who and when are kept on the row."""
    alert = get_object_or_404(
        GwAlert, pk=alert_pk, gateway_id=pk, acknowledged_at__isnull=True
    )
    GwAlert.objects.filter(pk=alert.pk).update(
        acknowledged_by=request.user, acknowledged_at=timezone.now()
    )
    messages.success(request, _("Alert acknowledged."))
    return redirect("cgw-gateway", pk=pk)


@login_required
@install_required
@permission_required(VIEW)
def cgw_gateway_alerts(request, pk):
    """Previously acknowledged alerts, with who closed them."""
    gw = get_object_or_404(CgwGateway, pk=pk)
    alerts = GwAlert.objects.filter(
        gateway=gw, acknowledged_at__isnull=False
    ).select_related("acknowledged_by")
    for alert in alerts:
        alert.text = ALERT_TEXT.get(alert.code, alert.code)
    return render(
        request,
        "biometric/cgw/alerts.html",
        {
            "gw": gw,
            "alerts": alerts,
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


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
    people = access.describe_lift_board(board) if board.state == "approved" else []
    entries, missing = _board_comparison(board, people)
    return {
        "board": board,
        "gw": board.gateway,
        "floor_formset": floor_formset,
        "people": people,
        "board_entries": entries,
        "missing_on_board": missing,
        "board_info_rows": board_info_rows(board),
        "can_manage": request.user.has_perm(MANAGE),
    }


BOARD_INFO_LABELS = {
    "getDeviceInfo": [
        ("deviceKey", _lazy("Device key")),
        ("firmWareVer", _lazy("Firmware")),
        ("doorType", _lazy("Doors")),
        ("regPowCnt", _lazy("People the board reports")),
        ("newLogCnt", _lazy("New logs")),
        ("closeDelay", _lazy("Close delay (s)")),
    ],
    "getConfig": [
        ("appFirstFloor", _lazy("First floor from the app")),
        ("logSaveType", _lazy("Log save type")),
        ("reVerify", _lazy("Re-verify")),
    ],
    "getLogCount": [
        ("oldLogCnt", _lazy("Old logs")),
        ("readPos", _lazy("Read position")),
        ("writePos", _lazy("Write position")),
    ],
}


def board_info_rows(board):
    rows = []
    for api, labels in BOARD_INFO_LABELS.items():
        data = (board.board_info or {}).get(api) or {}
        for key, label in labels:
            if key in data:
                rows.append((label, data[key]))
    return rows


def _board_comparison(board, people):
    """The board's entries next to the app's people; floors are compared."""
    names = {f.door_id: f.name for f in board.floors.all()}
    by_user = {person.user_id: person for person in people}
    rows, seen = [], set()
    for entry in board.board_entries or []:
        user_id = str(entry.get("cardSN") or "")
        person = by_user.get(user_id)
        floors = list(entry.get("floors") or [])
        if person is None:
            state = "extra"
        else:
            seen.add(user_id)
            app_floors = sorted(door for door, _name, _lobby in person.floors)
            state = "match" if sorted(floors) == app_floors else "differs"
        rows.append(
            {
                "user_id": user_id,
                "employee": person.employee if person else None,
                "floors": [names.get(door, str(door)) for door in floors],
                "begin": entry.get("validStart", ""),
                "end": entry.get("validEnd", ""),
                "state": state,
            }
        )
    # Only people the app gives floors to: the rest are meant to be absent.
    missing = [
        person for person in people if person.floors and person.user_id not in seen
    ]
    return rows, missing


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
def cgw_board_refresh(request, pk):
    """Ask the board for its device information, configuration and log counts."""
    from biometric.cgw import commands

    board = get_object_or_404(LiftBoard.objects.select_related("gateway"), pk=pk)
    if not board.gateway_id:
        messages.error(request, _("This board is not behind a gateway yet."))
        return redirect("cgw-board", pk=pk)
    commands.queue(board.gateway, CgwCommand.READ_BOARD, request.user, board=board.pk)
    messages.success(
        request, _("Reading the board. Its answer appears once it replies.")
    )
    return redirect("cgw-board", pk=pk)


@login_required
@install_required
@permission_required(MANAGE)
@require_POST
def cgw_board_entries(request, pk):
    """Read the entries currently on the board, to compare with the app."""
    from biometric.cgw import commands

    board = get_object_or_404(LiftBoard.objects.select_related("gateway"), pk=pk)
    if not board.gateway_id:
        messages.error(request, _("This board is not behind a gateway yet."))
        return redirect("cgw-board", pk=pk)
    commands.queue(board.gateway, CgwCommand.READ_ENTRIES, request.user, board=board.pk)
    messages.success(
        request, _("Reading the board's entries. They appear once it replies.")
    )
    return redirect("cgw-board", pk=pk)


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
