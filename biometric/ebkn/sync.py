"""
Push employees and their faces to EBKN terminals (US3, FR-014..FR-017).

Ported from the reference ``device-sync.js``. A change only marks a
(terminal, terminal user ID) pair dirty; the desired state is read when the
pair is processed:

* the user ID is mapped to an active employee on that terminal -> SetUserData
  ``Type=Set`` (plus the face when the photo changed);
* otherwise -> SetUserData ``Type=Delete``.

So any number of edits while a terminal is offline end in one push of the
current state (FR-016). A row is dequeued only if nobody re-marked it while
it was being pushed (its ``version`` is unchanged).

A face the terminal rejects is recorded with its reason and not sent again
until the photo itself changes (FR-017). The profile photo is never used.
"""

import base64
import logging
import re

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext as _

from biometric import access
from biometric.ebkn import access as ebkn_access
from biometric.ebkn import codec, faces
from biometric.ebkn.gateway import (
    LOGIN_HOOKS,
    POLL_HOOKS,
    TerminalTimeout,
    TerminalUnavailable,
    db,
)
from biometric.models import (
    BiometricEmployees,
    EbknUserState,
    EbknUserSync,
    EmployeeFacePhoto,
)

logger = logging.getLogger(__name__)

USER_ID_RE = re.compile(r"^[1-9][0-9]{0,7}$")  # 1..99999999
NAME_MAX = 32
FACE_OK = ("OK", "Success")
FACE_RETRY_LATER = "Device Not Ready"


def valid_user_id(user_id):
    return bool(USER_ID_RE.match(str(user_id or "")))


def terminal_name(employee):
    name = " ".join(
        part
        for part in (employee.employee_first_name, employee.employee_last_name)
        if part
    )
    return name.strip()[:NAME_MAX]


# -- queue (sync, ORM) -----------------------------------------------------


def mark_dirty(terminal, user_id, employee=None, with_photo=False):
    """Queue "make this user correct on this terminal". Wakes the gateway."""
    from biometric.ebkn.wake import wake

    if not user_id:
        return
    updated = EbknUserSync.objects.filter(terminal=terminal, user_id=user_id).update(
        version=F("version") + 1,
        employee=employee,
        updated_at=timezone.now(),
    )
    if updated:
        if with_photo:
            EbknUserSync.objects.filter(terminal=terminal, user_id=user_id).update(
                with_photo=True
            )
    else:
        EbknUserSync.objects.get_or_create(
            terminal=terminal,
            user_id=user_id,
            defaults={"employee": employee, "with_photo": with_photo},
        )
    transaction.on_commit(wake)
    _mark_lift([(terminal, user_id, employee)])


def _mark_lift(pairs):
    """Behind a Canopi Gateway, the same user also goes to its lift (005)."""
    from biometric.cgw.lift_sync import mark_from_terminals

    mark_from_terminals(pairs)


def mark_employee(employee, with_photo=False):
    """Every EBKN terminal the employee is mapped to."""
    for mapping in BiometricEmployees.objects.filter(
        employee_id=employee, device_id__machine_type="ebkn"
    ).select_related("device_id__ebkn_terminal"):
        terminal = getattr(mapping.device_id, "ebkn_terminal", None)
        if terminal is not None:
            mark_dirty(terminal, mapping.user_id, employee, with_photo)


def mark_many(pairs):
    """
    Queue many (terminal, user ID, employee) pairs at once (access-control
    changes can touch a whole company): one UPDATE for the rows already
    queued, one bulk INSERT for the rest, one wake-up.
    """
    from biometric.ebkn.wake import wake

    pairs = list(pairs)
    _mark_lift(pairs)
    wanted = {}
    for terminal, user_id, employee in pairs:
        if terminal is not None and user_id:
            wanted[(terminal.pk, str(user_id))] = getattr(employee, "pk", employee)
    if not wanted:
        return 0
    by_terminal = {}
    for terminal_id, user_id in wanted:
        by_terminal.setdefault(terminal_id, []).append(user_id)
    existing = set()
    for terminal_id, user_ids in by_terminal.items():
        rows = EbknUserSync.objects.filter(
            terminal_id=terminal_id, user_id__in=user_ids
        )
        existing.update(
            (terminal_id, u) for u in rows.values_list("user_id", flat=True)
        )
        rows.update(version=F("version") + 1, updated_at=timezone.now())
    EbknUserSync.objects.bulk_create(
        [
            EbknUserSync(terminal_id=t, user_id=u, employee_id=wanted[(t, u)])
            for (t, u) in wanted
            if (t, u) not in existing
        ],
        ignore_conflicts=True,
    )
    transaction.on_commit(wake)
    return len(wanted)


def _plan(row_pk):
    """What to send for one queue row, read now (not when it was queued)."""
    row = (
        EbknUserSync.objects.select_related("terminal", "employee")
        .filter(pk=row_pk)
        .first()
    )
    if row is None:
        return None
    mapping = (
        BiometricEmployees.objects.filter(
            device_id=row.terminal.device_id, user_id=row.user_id
        )
        .select_related("employee_id")
        .first()
    )
    plan = {
        "pk": row.pk,
        "version": row.version,
        "user_id": row.user_id,
        "mapping_id": mapping.pk if mapping else None,
    }
    employee = mapping.employee_id if mapping else None
    if employee is None or not employee.is_active:
        plan["action"] = "delete"
        return plan
    plan.update(action="set", name=terminal_name(employee))
    if not valid_user_id(row.user_id):
        plan["error"] = _("Terminal user IDs must be numbers from 1 to 99999999.")
        return plan
    # Access rules (specs/004-access-control): the zones this user needs are
    # allocated here, under the terminal's op_lock, and pushed before them.
    try:
        windows = access.effective_windows(employee, row.terminal.device)
        plan["time_sets"] = ebkn_access.time_sets(row.terminal, windows)
    except ebkn_access.ZoneLimit as error:
        plan["error"] = str(error)
        return plan
    plan["zones"] = ebkn_access.zones_to_push(row.terminal, plan["time_sets"])
    plan["period"] = ebkn_access.period_value(access.validity(employee))
    if row.with_photo:
        plan["face"] = _face_plan(employee, mapping)
    return plan


def _face_plan(employee, mapping):
    face_photo = EmployeeFacePhoto.objects.filter(employee=employee).first()
    state = EbknUserState.objects.filter(mapping=mapping).first()
    if face_photo is None or not face_photo.photo:
        if state and state.face == "accepted":
            # The photo was removed: the terminal still knows the old face.
            return {"remove": True}
        return {"skip": "none"}
    try:
        with face_photo.photo.open("rb") as handle:
            raw = handle.read()
    except (OSError, ValueError):
        return {"reject": _("The face photo file is missing.")}
    digest = faces.digest(raw)
    if state and state.photo_digest == digest and state.face == "rejected":
        return {"skip": "rejected"}  # not retried until the photo changes
    if state and state.photo_digest == digest and state.face == "accepted":
        return {"skip": "accepted"}
    try:
        jpeg = faces.prepare(raw)
    except faces.FaceImageError as error:
        return {"reject": str(error), "digest": digest}
    return {
        "data": base64.b64encode(jpeg).decode("ascii"),
        "size": len(jpeg),
        "digest": digest,
    }


def _state(mapping_id, **fields):
    if mapping_id is None:
        return
    EbknUserState.objects.update_or_create(mapping_id=mapping_id, defaults=fields)


def _done(plan, result, face=None):
    """Record the outcome; dequeue unless the row was re-marked meanwhile."""
    now = timezone.now()
    if plan["action"] == "set":
        fields = {"result": result, "synced_at": now}
        if "time_sets" in plan:
            fields.update(time_sets=plan["time_sets"], period=plan["period"])
        if face:
            fields.update(face)
        _state(plan["mapping_id"], **fields)
    # Re-marked during the push: the row stays and the next drain pushes again.
    EbknUserSync.objects.filter(pk=plan["pk"], version=plan["version"]).delete()


def _failed(plan, error):
    EbknUserSync.objects.filter(pk=plan["pk"]).update(
        attempts=F("attempts") + 1, last_error=str(error)[:2000]
    )
    if plan.get("action") == "set":
        _state(plan["mapping_id"], result="failed")


# -- push (async) ----------------------------------------------------------


async def sync_row(gateway, terminal_id, row_pk):
    """Push one queue row. Returns synced / deleted / failed / idle."""
    plan = await db(_plan, row_pk)
    if plan is None:
        return "idle"
    user_id = plan["user_id"]
    try:
        if plan["action"] == "delete":
            await gateway.request(
                terminal_id, "SetUserData", UserID=user_id, Type="Delete"
            )
            # Any answer ends it: Fail usually means "not on the terminal".
            await db(_done, plan, "deleted")
            if plan["mapping_id"]:
                await db(_state, plan["mapping_id"], result="deleted")
            return "deleted"

        if plan.get("error"):
            await db(_failed, plan, plan["error"])
            return "failed"

        for zone in plan.get("zones", []):
            reply = await gateway.request(
                terminal_id,
                "SetAccessTimeZone",
                TimeZoneNo=str(zone["number"]),
                **ebkn_access.section_fields(zone["sections"]),
            )
            outcome = (reply.get("Result") or "").strip()
            if outcome != "OK":
                error = f"SetAccessTimeZone {zone['number']}: {outcome or '?'}"
                await db(
                    ebkn_access.mark_zone_failed, terminal_id, zone["number"], error
                )
                await db(_failed, plan, error)
                return "failed"
            await db(
                ebkn_access.mark_pushed, terminal_id, zone["number"], zone["sections"]
            )

        if (plan.get("face") or {}).get("remove"):
            # No call removes only a face: re-create the user without one.
            await gateway.request(
                terminal_id, "SetUserData", UserID=user_id, Type="Delete"
            )
        reply = await gateway.request(
            terminal_id,
            "SetUserData",
            UserID=user_id,
            Type="Set",
            Name=codec.encode_name(plan["name"]),
            Privilege="User",
            Enabled="Yes",
            Depart="0",
            AllowNoCertificate="Yes",
            **_access_fields(plan),
        )
        if reply.get("Result") != "OK":
            await db(_failed, plan, f"SetUserData: {reply.get('Result') or '?'}")
            return "failed"

        face = await _push_face(gateway, terminal_id, user_id, plan.get("face"))
        if face == "retry":
            await db(_failed, plan, FACE_RETRY_LATER)
            return "failed"
        await db(_done, plan, "synced", face)
        return "synced"
    except (TerminalTimeout, TerminalUnavailable) as error:
        # Transport trouble: stays queued for the next login or tick.
        await db(_failed, plan, error)
        return "failed"


def _access_fields(plan):
    """TimeSet1..5 and UserPeriod_* for SetUserData (contracts/ebkn-access.md)."""
    if "time_sets" not in plan:
        return {}
    fields = {
        f"TimeSet{i}": str(number) for i, number in enumerate(plan["time_sets"], 1)
    }
    fields.update(ebkn_access.period_fields(plan["period"]))
    return fields


async def _push_face(gateway, terminal_id, user_id, face):
    """EbknUserState face fields to record, None to leave them, or 'retry'."""
    if not face:
        return None
    if face.get("skip") == "none" or face.get("remove"):
        return {"face": "none", "face_reason": "", "photo_digest": ""}
    if face.get("skip"):
        return None
    if face.get("reject"):
        return {
            "face": "rejected",
            "face_reason": face["reject"][:255],
            "photo_digest": face.get("digest", ""),
        }
    fields = {
        "UserID": user_id,
        "PhotoSize": str(face["size"]),
        "PhotoData": face["data"],
    }
    await gateway.request(terminal_id, "SetUserPhoto", **fields)
    reply = await gateway.request(terminal_id, "EnrollFaceByPhoto", **fields)
    result = (reply.get("Result") or "").strip()
    if result in FACE_OK:
        return {"face": "accepted", "face_reason": "", "photo_digest": face["digest"]}
    if result == FACE_RETRY_LATER:
        return "retry"
    reason = (reply.get("Reason") or result or _("No reason given")).strip()
    return {
        "face": "rejected",
        "face_reason": reason[:255],
        "photo_digest": face["digest"],
    }


def _queued_rows(terminal_id):
    return list(
        EbknUserSync.objects.filter(terminal_id=terminal_id)
        .order_by("updated_at")
        .values_list("pk", flat=True)
    )


async def drain(gateway, terminal_id):
    """Push every queued row of one terminal, oldest first."""
    totals = {"synced": 0, "deleted": 0, "failed": 0, "idle": 0}
    async with gateway.op_lock(terminal_id):
        for row_pk in await db(_queued_rows, terminal_id):
            conn = gateway.by_terminal.get(terminal_id)
            if conn is None or not conn.trusted:
                break
            totals[await sync_row(gateway, terminal_id, row_pk)] += 1
        if totals["synced"] or totals["deleted"]:
            await db(ebkn_access.release_unused, terminal_id)
    return totals


def _terminals_with_work(terminal_ids):
    return set(
        EbknUserSync.objects.filter(terminal_id__in=terminal_ids)
        .values_list("terminal_id", flat=True)
        .distinct()
    )


async def drain_on_login(gateway, conn):
    await drain(gateway, conn.terminal_id)


async def drain_queued(gateway):
    """Poll hook: start a drain for each trusted terminal that has work."""
    trusted = [tid for tid, conn in gateway.by_terminal.items() if conn.trusted]
    if not trusted:
        return
    for terminal_id in await db(_terminals_with_work, trusted):
        if not gateway.op_lock(terminal_id).locked():
            gateway.spawn(drain(gateway, terminal_id), f"sync terminal {terminal_id}")


LOGIN_HOOKS.append(drain_on_login)
POLL_HOOKS.append(drain_queued)
