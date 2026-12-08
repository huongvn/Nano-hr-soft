"""
Gateway actions from the web app: status refresh, lift settings and restart
(specs/005-cgw-lift-gateway, R9; FR-017).

Like 002, the view writes a ``CgwCommand`` row and wakes the gateway. The poll
hook claims queued commands for connected, approved gateways and runs them on
the gateway's own socket. A gateway that never answers fails after two minutes
instead of leaving the row queued forever. Firmware upgrade is deliberately
not runnable here (FR-018).
"""

import logging
from datetime import timedelta

from django.utils import timezone

from biometric.cgw import events
from biometric.ebkn import codec
from biometric.ebkn.gateway import POLL_HOOKS, TerminalTimeout, TerminalUnavailable, db
from biometric.models import CgwCommand

logger = logging.getLogger(__name__)

OFFLINE_GIVE_UP = timedelta(minutes=2)
CONFIG_FIELDS = (
    "LiftTrigger",
    "LiftMode",
    "WiegandD0Gpio",
    "WiegandD1Gpio",
    "AllowedActions",
)


# -- queue (sync, ORM) ----------------------------------------------------


def queue(gateway, kind, user=None, **args):
    """Create a command row and wake the gateway. Used by the web views."""
    from biometric.ebkn.wake import wake

    command = CgwCommand.objects.create(
        gateway=gateway, kind=kind, args=args, requested_by=user
    )
    wake()
    return command


def _claim(connected_ids):
    """Queued commands of connected gateways -> running; give up on offline ones."""
    now = timezone.now()
    CgwCommand.objects.filter(
        status="queued",
        kind__in=CgwCommand.RUNNABLE,
        created_at__lt=now - OFFLINE_GIVE_UP,
    ).exclude(gateway_id__in=connected_ids).update(
        status="failed",
        result={"error": "The gateway was not connected."},
        finished_at=now,
    )
    claimed = []
    for command in CgwCommand.objects.filter(
        status="queued",
        kind__in=CgwCommand.RUNNABLE,
        gateway_id__in=connected_ids,
    ).order_by("created_at"):
        updated = CgwCommand.objects.filter(pk=command.pk, status="queued").update(
            status="running"
        )
        if updated:
            claimed.append(command)
    return claimed


def _finish(command_pk, status, result):
    CgwCommand.objects.get(pk=command_pk).finish(status, result)


# -- runners (async) ------------------------------------------------------


async def _request(gateway, gateway_id, name, fields=None):
    """One request on the gateway socket; a child serial is never used here."""
    conn = gateway.by_gateway.get(gateway_id)
    if conn is None or conn.closed or not conn.trusted:
        raise TerminalUnavailable(f"gateway {gateway_id} is not connected")
    text = codec.build_request(
        name,
        DeviceSerialNo=conn.serial,
        **{k: v for k, v in (fields or {}).items() if v != ""},
    )
    return await gateway.request_on(conn, name, text)


def _outcome(reply):
    """The gateway's Result and Reason, shown to the user as received (§5.5)."""
    result = (reply.get("Result") or "").strip() or "OK"
    reason = (reply.get("Reason") or "").strip()
    return {
        "Result": result,
        "Reason": reason,
        "ok": result == "OK" and not reason,
    }


async def get_status(gateway, gateway_id, args):
    reply = await _request(gateway, gateway_id, "GetGwStatus")
    outcome = _outcome(reply)
    if outcome["ok"]:
        await db(events.gw_status, gateway_id, reply.fields, force=True)
    return outcome


async def set_config(gateway, gateway_id, args):
    changes = {
        key: (args.get("changes") or {}).get(key)
        for key in CONFIG_FIELDS
        if (args.get("changes") or {}).get(key) not in (None, "")
    }
    reply = await _request(gateway, gateway_id, "SetGwConfig", changes)
    return _outcome(reply)


async def reboot(gateway, gateway_id, args):
    reply = await _request(gateway, gateway_id, "RebootGw")
    # The gateway answers before it goes away; do not wait for it to reconnect.
    return _outcome(reply)


RUNNERS = {
    CgwCommand.GET_STATUS: get_status,
    CgwCommand.SET_CONFIG: set_config,
    CgwCommand.REBOOT: reboot,
}


async def run_command(gateway, command):
    runner = RUNNERS.get(command.kind)
    if runner is None:
        await db(_finish, command.pk, "failed", {"error": "Not supported yet."})
        return
    try:
        result = await runner(gateway, command.gateway_id, command.args or {})
    except TerminalTimeout:
        await db(
            _finish, command.pk, "failed", {"error": "The gateway did not answer."}
        )
    except TerminalUnavailable:
        await db(
            _finish, command.pk, "failed", {"error": "The gateway was not connected."}
        )
    except Exception as error:
        logger.exception("CGW command %s failed", command.pk)
        await db(_finish, command.pk, "failed", {"error": str(error)[:500]})
    else:
        await db(
            _finish,
            command.pk,
            "done" if result["ok"] else "failed",
            result,
        )


async def run_queued(gateway):
    """Poll hook: start every claimable command, one task per gateway."""
    busy = getattr(gateway, "_cgw_command_busy", None)
    if busy is None:
        busy = gateway._cgw_command_busy = set()
    connected = [
        gateway_id
        for gateway_id, conn in gateway.by_gateway.items()
        if conn.trusted and gateway_id not in busy
    ]
    commands = await db(_claim, connected)
    by_gateway = {}
    for command in commands:
        by_gateway.setdefault(command.gateway_id, []).append(command)

    for gateway_id, pending in by_gateway.items():
        busy.add(gateway_id)

        async def run_all(gateway_id=gateway_id, pending=pending):
            try:
                async with gateway.op_lock(("cgw", gateway_id)):
                    for command in pending:
                        await run_command(gateway, command)
            finally:
                busy.discard(gateway_id)

        gateway.spawn(run_all(), f"commands for gateway {gateway_id}")


POLL_HOOKS.append(run_queued)
