"""
Floor permissions on the lift board (specs/005-cgw-lift-gateway, research R7).

Like the 002 user sync: a change only marks (board, user ID) dirty; when the
row is processed the current state is read and either the person's full
entry is pushed (setUserPower opType 1) or the person is removed (opType 0).
A row is dequeued only if nobody re-marked it during the push.

The entry (contract §4.2, §7): cardSN = the person's FaceID user ID (D14),
timeGroup 0 (D34: hours are checked by the FaceID terminal), passTimes 0 (D15),
the union of their floors, and their 004 validity window. It never depends on
face enrolment (D36).
"""

import logging

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from biometric import access
from biometric.cgw import connection as cgw_connection
from biometric.cgw import liftxml
from biometric.ebkn.gateway import POLL_HOOKS, TerminalTimeout, TerminalUnavailable, db
from biometric.models import LiftBoard, LiftUserState, LiftUserSync

logger = logging.getLogger(__name__)

NAME_MAX = 32


# -- queue (sync, ORM) ---------------------------------------------------------------


def mark_lift(pairs):
    """Queue (board, user_id, employee) triples; one wake-up."""
    from biometric.ebkn.wake import wake

    wanted = {}
    for board, user_id, employee in pairs:
        if board is not None and user_id:
            wanted[(getattr(board, "pk", board), str(user_id))] = getattr(
                employee, "pk", employee
            )
    if not wanted:
        return 0
    by_board = {}
    for board_id, user_id in wanted:
        by_board.setdefault(board_id, []).append(user_id)
    existing = set()
    for board_id, user_ids in by_board.items():
        rows = LiftUserSync.objects.filter(board_id=board_id, user_id__in=user_ids)
        existing.update((board_id, u) for u in rows.values_list("user_id", flat=True))
        rows.update(version=F("version") + 1, updated_at=timezone.now())
    LiftUserSync.objects.bulk_create(
        [
            LiftUserSync(board_id=b, user_id=u, employee_id=wanted[(b, u)])
            for (b, u) in wanted
            if (b, u) not in existing
        ],
        ignore_conflicts=True,
    )
    transaction.on_commit(wake)
    return len(wanted)


def _boards_of_gateways(gateway_ids):
    boards = {}
    for board in LiftBoard.objects.entire().filter(
        gateway_id__in=gateway_ids, state="approved"
    ):
        boards.setdefault(board.gateway_id, []).append(board)
    return boards


def mark_from_terminals(pairs):
    """
    From 002/004 (terminal, user_id, employee) pairs: queue the same user on
    the approved boards of the terminal's gateway. Direct terminals: no-op.
    """
    behind = [(t, u, e) for t, u, e in pairs if t is not None and t.gateway_id]
    if not behind:
        return 0
    boards = _boards_of_gateways({t.gateway_id for t, _u, _e in behind})
    return mark_lift(
        [
            (board, user_id, employee)
            for terminal, user_id, employee in behind
            for board in boards.get(terminal.gateway_id, [])
        ]
    )


def mark_board(board):
    """Everyone enrolled behind the board's gateway (approval, re-send all)."""
    return mark_lift(
        [(board, user_id, emp) for user_id, emp in access.lift_people(board).items()]
    )


def mark_level(level, assignments=None, boards=None):
    """People covered by ``level`` on the boards of its floors (or ``boards``)."""
    assignments = list(level.assignments.all() if assignments is None else assignments)
    if not assignments:
        return 0
    if boards is None:
        boards = (
            LiftBoard.objects.entire().filter(floors__access_levels=level).distinct()
        )
    covered = access.covered_employee_ids(assignments)
    pairs = []
    for board in boards:
        for user_id, employee in access.lift_people(board).items():
            if employee.pk in covered:
                pairs.append((board, user_id, employee))
    return mark_lift(pairs)


# -- planning (sync, ORM) ----------------------------------------------------------------


def _plan(row_pk):
    row = (
        LiftUserSync.objects.select_related("board__gateway").filter(pk=row_pk).first()
    )
    if row is None:
        return None
    board = row.board
    employee = access.lift_people(board).get(row.user_id)
    plan = {
        "pk": row.pk,
        "version": row.version,
        "board_id": board.pk,
        "serial": board.serial,
        "user_id": row.user_id,
        "employee_id": employee.pk if employee else None,
    }
    floors = (
        access.Resolver().floors(employee, board)
        if employee and employee.is_active
        else []
    )
    if not floors:
        plan.update(action="remove", floors=[], begin="", end="")
        entry = {"opType": 0, "cardSN": row.user_id}
    else:
        begin, end = access.lift_window(employee)
        plan.update(action="set", floors=floors, begin=begin, end=end)
        entry = {
            "opType": 1,
            "cardSN": row.user_id,
            "Name": (employee.get_full_name() or "")[:NAME_MAX],
            "password": "",
            "isSuper": 0,
            "beginExpDate": begin,
            "endExpDate": end,
            "passTimes": 0,
            "timeGroup": 0,
            "accNo": 0,
            "isManager": 0,
            "doorPower": [{"doorId": d} for d in floors],
        }
    plan["xml"] = liftxml.build("setUserPower", {"powerList": [entry]}, board.serial)
    return plan


def _done(plan):
    now = timezone.now()
    removed = plan["action"] == "remove"
    LiftUserState.objects.update_or_create(
        board_id=plan["board_id"],
        user_id=plan["user_id"],
        defaults={
            "employee_id": plan["employee_id"],
            "floors": plan["floors"],
            "begin": plan["begin"],
            "end": plan["end"],
            "present": not removed,
            "result": "removed" if removed else "synced",
            "reason": "",
            "synced_at": now,
        },
    )
    LiftUserSync.objects.filter(pk=plan["pk"], version=plan["version"]).delete()


def _failed(plan, reason):
    LiftUserSync.objects.filter(pk=plan["pk"]).update(
        attempts=F("attempts") + 1, last_error=str(reason)[:2000]
    )
    LiftUserState.objects.update_or_create(
        board_id=plan["board_id"],
        user_id=plan["user_id"],
        defaults={
            "employee_id": plan["employee_id"],
            "result": "failed",
            "reason": str(reason)[:255],
        },
    )


# -- push (async) --------------------------------------------------------------------------


async def sync_row(gateway, board_id, row_pk):
    plan = await db(_plan, row_pk)
    if plan is None:
        return "idle"
    board = gateway.by_board.get(board_id)
    if board is None or not board.trusted:
        return "offline"
    try:
        reply = await gateway.request_on(
            board,
            "setUserPower",
            plan["xml"],
            still_current=lambda: gateway.by_board.get(board_id) is board,
        )
    except (TerminalTimeout, TerminalUnavailable) as error:
        await db(_failed, plan, error)
        return "failed"
    result = liftxml.parse_response(reply)
    # Contract §4.1: GwResult=OK is only valid transport; result=true is the
    # board accepting the command. A refusal (result=false) is a failure for
    # removals too - the person's access may still be on the board. No
    # "already absent" board response is documented in findings.md or the
    # contract/fixtures, so there is no exception to keep.
    if result.ok:
        await db(_done, plan)
        return "synced"
    await db(_failed, plan, result.reason)
    return "failed"


def _queued_rows(board_id):
    return list(
        LiftUserSync.objects.filter(board_id=board_id)
        .order_by("updated_at")
        .values_list("pk", flat=True)
    )


async def drain(gateway, board_id):
    totals = {"synced": 0, "failed": 0, "idle": 0, "offline": 0}
    async with gateway.op_lock(("lift", board_id)):
        for row_pk in await db(_queued_rows, board_id):
            outcome = await sync_row(gateway, board_id, row_pk)
            totals[outcome] += 1
            if outcome == "offline":
                break
    return totals


def _boards_with_work(board_ids):
    return set(
        LiftUserSync.objects.filter(board_id__in=board_ids)
        .values_list("board_id", flat=True)
        .distinct()
    )


async def drain_queued(gateway):
    """Poll hook: drain every bound board that has queued rows."""
    bound = list(gateway.by_board)
    if not bound:
        return
    for board_id in await db(_boards_with_work, bound):
        if not gateway.op_lock(("lift", board_id)).locked():
            gateway.spawn(drain(gateway, board_id), f"lift board {board_id}")


async def drain_on_bind(gateway, board_id):
    await drain(gateway, board_id)


POLL_HOOKS.append(drain_queued)
cgw_connection.BOARD_BOUND_HOOKS.append(drain_on_bind)
