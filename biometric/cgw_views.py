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
