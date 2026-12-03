"""
Admin requests the gateway runs against a terminal (FR-011, FR-013, FR-024).

The web app writes an ``EbknCommand`` row and wakes the gateway. On every
tick the gateway picks up queued commands for connected, trusted terminals
and runs each in its own task, so one slow terminal never holds up another
(FR-023). A command whose terminal stays offline fails after a while instead
of waiting forever.
"""

import logging
from datetime import datetime, time, timedelta

from django.utils import timezone

from biometric.ebkn import codec, logs, session
from biometric.ebkn.gateway import (
    LOGIN_HOOKS,
    POLL_HOOKS,
    TerminalTimeout,
    TerminalUnavailable,
    db,
)
from biometric.models import EbknCommand, EbknLog

logger = logging.getLogger(__name__)

OFFLINE_GIVE_UP = timedelta(minutes=2)
MAX_LOGS_PER_FETCH = 600000


# -- queue (sync, ORM) -----------------------------------------------------


def queue(terminal, kind, user=None, **args):
    """Create a command row and wake the gateway. Used by the web views."""
    from biometric.ebkn.wake import wake

    command = EbknCommand.objects.create(
        terminal=terminal, kind=kind, args=args, requested_by=user
    )
    wake()
    return command


def record(terminal, kind, user=None, **result):
    """An admin action done in the web app itself: audit row only (FR-024)."""
    return EbknCommand.objects.create(
        terminal=terminal,
        kind=kind,
        requested_by=user,
        status="done",
        result=result,
        finished_at=timezone.now(),
    )


def _claim(connected_ids):
    """Queued commands of connected terminals -> running; give up on offline ones."""
    now = timezone.now()
    EbknCommand.objects.filter(
        status="queued",
        kind__in=EbknCommand.RUNNABLE,
        created_at__lt=now - OFFLINE_GIVE_UP,
    ).exclude(terminal_id__in=connected_ids).update(
        status="failed",
        result={"error": "The terminal was not connected."},
        finished_at=now,
    )
    claimed = []
    for command in EbknCommand.objects.filter(
        status="queued",
        kind__in=EbknCommand.RUNNABLE,
        terminal_id__in=connected_ids,
    ).order_by("created_at"):
        updated = EbknCommand.objects.filter(pk=command.pk, status="queued").update(
            status="running"
        )
        if updated:
            claimed.append(command)
    return claimed


def _finish(command_pk, status, result):
    EbknCommand.objects.get(pk=command_pk).finish(status, result)


# -- runners (async) -------------------------------------------------------


async def sync_time(gateway, terminal_id, args):
    now = timezone.now()
    reply = await gateway.request(
        terminal_id, "SetTime", Time=codec.format_device_time(now)
    )
    if reply.get("Result") not in ("OK", ""):
        raise RuntimeError(f"SetTime answered {reply.get('Result')}")
    result = {"set_to": codec.format_device_time(now)}
    try:
        clock = await gateway.request(terminal_id, "GetTime")
        dev_time = clock.get("Time")
        if dev_time:
            await db(session.record_clock, terminal_id, dev_time)
            drift = codec.parse_device_time(dev_time) - timezone.now()
            result["drift_seconds"] = int(drift.total_seconds())
    except (TerminalTimeout, TerminalUnavailable, codec.CodecError):
        pass
    return result


def _range(args):
    tz = timezone.get_default_timezone()
    begin = datetime.fromisoformat(args["begin"]).date()
    end = datetime.fromisoformat(args.get("end") or args["begin"]).date()
    start = timezone.make_aware(datetime.combine(begin, time.min), tz)
    stop = timezone.make_aware(datetime.combine(end, time.max), tz)
    return start, stop


def _store_refetched(terminal_id, message, start, stop):
    """'new', 'known', 'skipped' or 'past_end' for one re-fetched log."""
    try:
        punched_at = codec.parse_device_time(message.get("Time"))
    except codec.CodecError:
        return "skipped"
    if punched_at > stop:
        return "past_end"
    if punched_at < start:
        return "skipped"
    try:
        log, created = logs.store_log(terminal_id, message, EbknLog.SOURCE_REFETCH)
    except logs.InvalidLog:
        return "skipped"
    if created:
        logs.apply_log(log.pk)
        return "new"
    return "known"


async def fetch_logs(gateway, terminal_id, args):
    """
    GetFirstGlog(StartTime) then GetNextGlog(LogID + 1) until the terminal
    says there are no more, or the logs pass the end of the range.
    """
    start, stop = _range(args)
    counts = {"new": 0, "known": 0, "skipped": 0}
    reply = await gateway.request(
        terminal_id,
        "GetFirstGlog",
        BeginLogPos="0",
        StartTime=codec.format_device_time(start),
    )
    read = 0
    while reply.get("Result") == "OK" and read < MAX_LOGS_PER_FETCH:
        read += 1
        outcome = await db(_store_refetched, terminal_id, reply, start, stop)
        if outcome == "past_end":
            break
        counts[outcome] += 1
        try:
            next_pos = int(reply.get("LogID")) + 1
        except (TypeError, ValueError):
            counts["error"] = "A log without LogID; stopped early."
            break
        reply = await gateway.request(
            terminal_id, "GetNextGlog", BeginLogPos=str(next_pos)
        )
    return counts


MAX_IMPORTED_USERS = 100000


def _user_row(reply):
    return {
        "user_id": (reply.get("UserID") or "").strip(),
        "name": codec.decode_name(reply.get("Name")),
        "enabled": reply.get("Enabled") != "No",
        "face": reply.get("FaceEnrolled") == "Yes",
    }


async def import_users(gateway, terminal_id, args):
    """
    Read the users already on the terminal (FR-018). Nothing is linked here:
    the admin confirms each suggested match on the import screen.
    """
    users = []
    reply = await gateway.request(terminal_id, "GetFirstUserData")
    while reply.get("Result") == "OK" and len(users) < MAX_IMPORTED_USERS:
        row = _user_row(reply)
        if row["user_id"]:
            users.append(row)
        if reply.get("More") != "Yes":
            break
        reply = await gateway.request(terminal_id, "GetNextUserData")
    return {"users": users}


async def read_setting(gateway, terminal_id, args):
    """
    GetDeviceInfoExt for one parameter (FR-013a). The document lists the
    names but not what Value1..Value5 mean, so everything the terminal sends
    back is kept for inspection.
    """
    reply = await gateway.request(
        terminal_id, "GetDeviceInfoExt", ParamName=args["param"]
    )
    skip = {"TerminalType", "TerminalID", "DeviceSerialNo"}
    return {
        "param": args["param"],
        "fields": {k: v for k, v in reply.fields.items() if k not in skip},
    }


def install_offset_minutes():
    """UTC offset of the install's TIME_ZONE right now, in minutes (420 = UTC+7)."""
    return int(timezone.localtime().utcoffset().total_seconds() // 60)


def format_offset(minutes):
    """420 -> 'UTC+07:00'."""
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return "?"
    sign = "+" if minutes >= 0 else "-"
    return f"UTC{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


NTP_VALUES = tuple(f"Value{i}" for i in range(1, 6))


async def set_time_zone(gateway, terminal_id, args):
    """
    Set the terminal's own time zone (FR-013a). In NTPServer, Value1 is the
    server, Value2 the UTC offset in minutes and Value3 the sync interval
    (read from a CP-K11-1000; see live-check.md T046). The current values are
    read and sent back with only Value2 changed, then read again to check,
    and the clock is set at once.
    """
    offset = int(args.get("offset", install_offset_minutes()))
    current = await gateway.request(
        terminal_id, "GetDeviceInfoExt", ParamName="NTPServer"
    )
    values = {key: current.fields.get(key, "") for key in NTP_VALUES}
    before = values["Value2"]
    values["Value2"] = str(offset)
    reply = await gateway.request(
        terminal_id, "SetDeviceInfoExt", ParamName="NTPServer", **values
    )
    if reply.get("Result") not in ("OK", ""):
        raise RuntimeError(f"SetDeviceInfoExt answered {reply.get('Result')}")
    check = await gateway.request(
        terminal_id, "GetDeviceInfoExt", ParamName="NTPServer"
    )
    after = check.fields.get("Value2", "")
    if after != str(offset):
        raise RuntimeError(f"The terminal still reports offset {after} minutes.")
    result = {
        "before": before,
        "after": after,
        "ntp_server": values["Value1"],
        "interval": values["Value3"],
    }
    result.update(await sync_time(gateway, terminal_id, {}))
    return result


HEADER_FIELDS = {"TerminalType", "TerminalID", "DeviceSerialNo"}


async def read_access(gateway, terminal_id, args):
    """
    Read-only: access time zones and one user's record, kept raw for
    inspection (specs/004-access-control research R1, "To verify").
    Changes nothing on the terminal.
    """
    zones = {}
    for number in args.get("zones") or [0, 1]:
        reply = await gateway.request(
            terminal_id, "GetAccessTimeZone", TimeZoneNo=str(number)
        )
        zones[str(number)] = {
            k: v for k, v in reply.fields.items() if k not in HEADER_FIELDS
        }
    result = {"zones": zones}
    if args.get("user_id"):
        reply = await gateway.request(
            terminal_id, "GetUserData", UserID=str(args["user_id"])
        )
        result["user"] = {
            k: v
            for k, v in reply.fields.items()
            if k not in HEADER_FIELDS and k not in ("FaceData", "PhotoData")
        }
    return result


RUNNERS = {
    EbknCommand.SYNC_TIME: sync_time,
    EbknCommand.FETCH_LOGS: fetch_logs,
    EbknCommand.IMPORT_USERS: import_users,
    EbknCommand.READ_SETTING: read_setting,
    EbknCommand.SET_TIME_ZONE: set_time_zone,
    EbknCommand.READ_ACCESS: read_access,
}


async def run_command(gateway, command):
    runner = RUNNERS.get(command.kind)
    if runner is None:
        await db(_finish, command.pk, "failed", {"error": "Not supported yet."})
        return
    try:
        result = await runner(gateway, command.terminal_id, command.args or {})
    except TerminalTimeout:
        await db(
            _finish, command.pk, "failed", {"error": "The terminal did not answer."}
        )
    except TerminalUnavailable:
        await db(_finish, command.pk, "failed", {"error": "The terminal disconnected."})
    except Exception as error:
        logger.exception("EBKN command %s failed", command.pk)
        await db(_finish, command.pk, "failed", {"error": str(error)[:500]})
    else:
        await db(_finish, command.pk, "done", result)


async def run_queued(gateway):
    """Poll hook: start every claimable command, one task per terminal."""
    busy = getattr(gateway, "_command_busy", None)
    if busy is None:
        busy = gateway._command_busy = set()
    connected = [
        terminal_id
        for terminal_id, conn in gateway.by_terminal.items()
        if conn.trusted and terminal_id not in busy
    ]
    commands = await db(_claim, connected)
    by_terminal = {}
    for command in commands:
        by_terminal.setdefault(command.terminal_id, []).append(command)

    for terminal_id, pending in by_terminal.items():
        busy.add(terminal_id)

        async def run_all(terminal_id=terminal_id, pending=pending):
            try:
                async with gateway.op_lock(terminal_id):
                    for command in pending:
                        await run_command(gateway, command)
            finally:
                busy.discard(terminal_id)

        gateway.spawn(run_all(), f"commands for terminal {terminal_id}")


async def read_clock_on_login(gateway, conn):
    """Show the terminal clock as soon as it is trusted (quickstart Q2)."""
    try:
        reply = await gateway.request(conn.terminal_id, "GetTime")
    except (TerminalTimeout, TerminalUnavailable):
        return
    if reply.get("Time"):
        await db(session.record_clock, conn.terminal_id, reply.get("Time"))


POLL_HOOKS.append(run_queued)
LOGIN_HOOKS.append(read_clock_on_login)
