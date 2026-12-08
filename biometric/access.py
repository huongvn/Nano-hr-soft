"""
Effective access, vendor-neutral (specs/004-access-control, research R2).

Answers "when may this employee pass at this terminal, and between which
dates", and checks a terminal's limits before a change is saved. Results use
plain weeks (see ``access_windows``), never terminal types, so every vendor's
encoder and the access view read the same answers.

Rules (spec FR-005..FR-011):

* an employee is covered by assignments to them, to their current
  department, and to their current company; inactive employees by none;
* on a terminal no covering level includes, the employee is unrestricted;
* otherwise the windows of every covering level on that terminal combine;
* validity dates come from an override, else from Work Information; they are
  sent only once the employee's company switched them on.

Rule lookups use ``.entire()``: the effective access of an employee does not
depend on the company the viewer has selected.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from django.utils import timezone
from django.utils.translation import gettext as _

from biometric.access_windows import (
    DAYS,
    day_name,
    format_minute,
    slot_patterns,
    slots_needed,
    union,
)

UNRESTRICTED = "unrestricted"

# Per terminal type: (windows per person per day, distinct patterns per terminal).
LIMITS = {"ebkn": (5, 48)}

STATUS_VALID = "valid"
STATUS_EXPIRED = "expired"
STATUS_NOT_YET = "not_yet_valid"


def today():
    return timezone.localdate()


# -- coverage ----------------------------------------------------------------


def _work(employee):
    from employee.models import EmployeeWorkInformation

    try:
        return employee.employee_work_info
    except EmployeeWorkInformation.DoesNotExist:
        return None


class Resolver:
    """
    All assignments loaded once, so effective access for many employees costs
    a fixed number of queries (limits check, bulk marking).
    """

    def __init__(self):
        from biometric.models import AccessAssignment

        self.by_employee = defaultdict(list)
        self.by_department = defaultdict(list)
        self.by_company = defaultdict(list)
        assignments = (
            AccessAssignment.objects.entire()
            .filter(is_active=True, level__is_active=True)
            .select_related("level__schedule")
            .prefetch_related("level__devices", "level__floors")
        )
        self.level_devices = {}
        # Lift floors per level: {level_pk: {(board_id, door_id), ...}} (005).
        self.level_floors = {}
        for assignment in assignments:
            level = assignment.level
            if level.pk not in self.level_devices:
                self.level_devices[level.pk] = {d.pk for d in level.devices.all()}
                self.level_floors[level.pk] = {
                    (f.board_id, f.door_id) for f in level.floors.all()
                }
            if assignment.employee_id:
                self.by_employee[assignment.employee_id].append(assignment)
            elif assignment.department_id:
                self.by_department[assignment.department_id].append(assignment)
            elif assignment.company_id:
                self.by_company[assignment.company_id].append(assignment)

    def assignments_for(self, employee):
        if not employee.is_active:
            return []
        work = _work(employee)
        found = list(self.by_employee.get(employee.pk, []))
        if work is not None:
            # Horilla names FKs "<x>_id": the raw ids are "<x>_id_id".
            found += self.by_department.get(work.department_id_id, [])
            found += self.by_company.get(work.company_id_id, [])
        return found

    def levels_for(self, employee, device):
        device_id = getattr(device, "pk", device)
        seen = set()
        result = []
        for assignment in self.assignments_for(employee):
            level = assignment.level
            if device_id not in self.level_devices.get(level.pk, ()):
                continue
            key = (level.pk, assignment.source)
            if key not in seen:
                seen.add(key)
                result.append((level, assignment.source))
        return result

    def windows(self, employee, device):
        levels = self.levels_for(employee, device)
        if not levels:
            return UNRESTRICTED
        return union(level.schedule.windows for level, _source in levels)

    def floors(self, employee, board):
        """Sorted door ids of ``board`` given by every level covering the employee."""
        board_id = getattr(board, "pk", board)
        doors = set()
        for assignment in self.assignments_for(employee):
            for floor_board, door in self.level_floors.get(assignment.level_id, ()):
                if floor_board == board_id:
                    doors.add(door)
        return sorted(doors)


def levels_for(employee, device):
    """[(level, source)] of the levels limiting ``employee`` on ``device``."""
    return Resolver().levels_for(employee, device)


def effective_windows(employee, device):
    """UNRESTRICTED, or the combined week of every covering level on ``device``."""
    return Resolver().windows(employee, device)


# -- who is affected by a change ----------------------------------------------


def covered_employee_ids(assignments):
    """Active employees the given assignments cover right now."""
    from employee.models import Employee

    employee_ids, departments, companies = set(), set(), set()
    for assignment in assignments:
        if assignment.employee_id:
            employee_ids.add(assignment.employee_id)
        elif assignment.department_id:
            departments.add(assignment.department_id)
        elif assignment.company_id:
            companies.add(assignment.company_id)
    ids = set(employee_ids)
    if departments:
        ids |= set(
            Employee.objects.entire()
            .filter(employee_work_info__department_id__in=departments)
            .values_list("pk", flat=True)
        )
    if companies:
        ids |= set(
            Employee.objects.entire()
            .filter(employee_work_info__company_id__in=companies)
            .values_list("pk", flat=True)
        )
    return ids


def ebkn_mappings(employee_ids=None, device_ids=None, company_id=None):
    """EBKN terminal mappings, optionally narrowed by employees and devices."""
    from biometric.models import BiometricEmployees

    mappings = BiometricEmployees.objects.filter(
        device_id__machine_type="ebkn", device_id__ebkn_terminal__isnull=False
    ).select_related("device_id__ebkn_terminal", "employee_id")
    if employee_ids is not None:
        mappings = mappings.filter(employee_id__in=list(employee_ids))
    if device_ids is not None:
        mappings = mappings.filter(device_id__in=list(device_ids))
    if company_id is not None:
        mappings = mappings.filter(
            employee_id__employee_work_info__company_id=company_id
        )
    return mappings


def pairs_for_mappings(mappings):
    return [(m.device_id.ebkn_terminal, m.user_id, m.employee_id) for m in mappings]


def pairs_for_level(level, assignments=None, device_ids=None):
    """Terminal users whose access depends on ``level``."""
    assignments = list(level.assignments.all() if assignments is None else assignments)
    if not assignments:
        return []
    if device_ids is None:
        device_ids = list(level.devices.values_list("pk", flat=True))
    if not device_ids:
        return []
    return pairs_for_mappings(
        ebkn_mappings(covered_employee_ids(assignments), device_ids)
    )


def pairs_for_employee(employee):
    return pairs_for_mappings(ebkn_mappings([employee.pk]))


# -- limits (FR-013) -----------------------------------------------------------


def check_limits(employees=None, devices=None):
    """
    Problems with the current saved state on the affected terminals: a person
    needing too many windows on a day, or a terminal needing too many
    patterns. Call inside the saving transaction and roll back on problems.
    Returns a list of translated messages (empty = within the limits).
    """
    from biometric.models import BiometricDevices, BiometricEmployees
    from employee.models import Employee

    device_ids = {getattr(d, "pk", d) for d in (devices or [])}
    if employees:
        device_ids |= set(
            BiometricEmployees.objects.filter(
                employee_id__in=[getattr(e, "pk", e) for e in employees]
            ).values_list("device_id", flat=True)
        )
    terminals = BiometricDevices.objects.filter(
        pk__in=[d for d in device_ids if d], machine_type__in=list(LIMITS)
    ).order_by("name")
    if not terminals:
        return []
    resolver = Resolver()
    problems = []
    for device in terminals:
        max_windows, max_patterns = LIMITS[device.machine_type]
        patterns = set()
        mappings = BiometricEmployees.objects.filter(device_id=device).values_list(
            "employee_id", flat=True
        )
        people = Employee.objects.entire().filter(pk__in=list(mappings), is_active=True)
        for person in people.select_related("employee_work_info"):
            week = resolver.windows(person, device)
            if week is UNRESTRICTED:
                continue
            needed = slots_needed(week)
            if needed > max_windows:
                busiest = max(DAYS, key=lambda d: len(week.get(str(d), [])))
                problems.append(
                    _(
                        "%(employee)s on %(terminal)s would need %(count)s time "
                        "windows on %(day)s (the terminal allows %(max)s)."
                    )
                    % {
                        "employee": person.get_full_name(),
                        "terminal": device.name,
                        "count": needed,
                        "day": day_name(busiest),
                        "max": max_windows,
                    }
                )
                continue
            patterns.update(slot_patterns(week))
        if len(patterns) > max_patterns:
            problems.append(
                _(
                    "%(terminal)s would need %(count)s time patterns (the "
                    "terminal allows %(max)s)."
                )
                % {"terminal": device.name, "count": len(patterns), "max": max_patterns}
            )
    return problems


# -- validity dates (FR-009..FR-011a) -----------------------------------------


@dataclass
class Validity:
    valid_from: date | None
    valid_to: date | None
    source: str  # override | work_info | off
    work_from: date | None = None
    work_to: date | None = None
    override: bool = False


def validity_enabled(company_id):
    from biometric.models import AccessControlSetting

    if not company_id:
        return False
    return (
        AccessControlSetting.objects.entire()
        .filter(company_id=company_id, validity_enabled=True)
        .exists()
    )


def dates_for(employee):
    """(valid_from, valid_to, source, work_from, work_to), ignoring the switch."""
    from biometric.models import AccessValidityOverride
    from employee.models import EmployeeWorkInformation

    # Read fresh: a cached work-info row would hide a date just changed.
    work = (
        EmployeeWorkInformation.objects.filter(employee_id=employee.pk)
        .values("date_joining", "contract_end_date")
        .first()
        or {}
    )
    work_from = work.get("date_joining")
    work_to = work.get("contract_end_date")
    override = AccessValidityOverride.objects.entire().filter(employee=employee).first()
    if override is not None:
        return override.valid_from, override.valid_to, "override", work_from, work_to
    return work_from, work_to, "work_info", work_from, work_to


def validity(employee):
    from employee.models import EmployeeWorkInformation

    valid_from, valid_to, source, work_from, work_to = dates_for(employee)
    company_id = (
        EmployeeWorkInformation.objects.filter(employee_id=employee.pk)
        .values_list("company_id", flat=True)
        .first()
    )
    if not validity_enabled(company_id):
        return Validity(
            None, None, "off", work_from, work_to, override=source == "override"
        )
    return Validity(
        valid_from, valid_to, source, work_from, work_to, override=source == "override"
    )


def status_of(valid_from, valid_to, on=None):
    on = on or today()
    if valid_to and on > valid_to:
        return STATUS_EXPIRED
    if valid_from and on < valid_from:
        return STATUS_NOT_YET
    return STATUS_VALID


def status_today(employee):
    valid_from, valid_to, *_rest = dates_for(employee)
    return status_of(valid_from, valid_to)


@dataclass
class ReviewRow:
    employee: object
    status: str
    valid_from: date | None
    valid_to: date | None
    source: str


def review_list(company):
    """Enrolled employees of ``company`` whose dates exclude today (FR-011a)."""
    company_id = getattr(company, "pk", company)
    seen = set()
    rows = []
    for mapping in ebkn_mappings(company_id=company_id).order_by(
        "employee_id__employee_first_name"
    ):
        employee = mapping.employee_id
        if employee.pk in seen or not employee.is_active:
            continue
        seen.add(employee.pk)
        valid_from, valid_to, source, *_rest = dates_for(employee)
        status = status_of(valid_from, valid_to)
        if status != STATUS_VALID:
            rows.append(ReviewRow(employee, status, valid_from, valid_to, source))
    return rows


# -- the employee access view (FR-016) ------------------------------------------


@dataclass
class TerminalAccess:
    device: object
    terminal: object
    mapping: object
    levels: list = field(default_factory=list)
    windows: object = UNRESTRICTED
    validity: Validity | None = None
    status_today: str = STATUS_VALID
    sync: str = "waiting"  # in_sync | waiting | failed
    reason: str = ""
    expected_time_sets: list | None = None
    expected_period: dict | None = None

    @property
    def unrestricted(self):
        return self.windows is UNRESTRICTED

    def week_rows(self):
        """[(day name, [(start, end), ...])] Monday first, for templates."""
        if self.unrestricted:
            return []
        return [
            (
                day_name(day),
                [
                    f"{format_minute(s)}–{format_minute(e)}"
                    for s, e in self.windows.get(str(day), [])
                ],
            )
            for day in DAYS
        ]


def _normal_sets(time_sets):
    """Factory TimeSets (all 0) and never-pushed ([]) both mean any time."""
    if not time_sets or list(time_sets) == [0, 0, 0, 0, 0]:
        return [0, 1, 1, 1, 1]
    return list(time_sets)


def _normal_period(period):
    if not period or not period.get("used"):
        return {"used": False}
    return period


def describe(employee):
    """Per EBKN terminal the employee is on: their effective access and sync."""
    from biometric.ebkn import access as ebkn_access
    from biometric.models import EbknUserState, EbknUserSync

    resolver = Resolver()
    current = validity(employee)
    rows = []
    for mapping in ebkn_mappings([employee.pk]).order_by("device_id__name"):
        device = mapping.device_id
        terminal = device.ebkn_terminal
        windows = resolver.windows(employee, device)
        row = TerminalAccess(
            device=device,
            terminal=terminal,
            mapping=mapping,
            levels=resolver.levels_for(employee, device),
            windows=windows,
            validity=current,
            status_today=status_today(employee),
        )
        row.expected_time_sets = ebkn_access.peek_time_sets(terminal, windows)
        row.expected_period = ebkn_access.period_value(current)
        queued = EbknUserSync.objects.filter(
            terminal=terminal, user_id=mapping.user_id
        ).first()
        state = EbknUserState.objects.filter(mapping=mapping).first()
        if queued is not None:
            if queued.attempts and queued.last_error:
                row.sync, row.reason = "failed", queued.last_error
            else:
                row.sync = "waiting"
        elif state is not None and state.result == "failed":
            row.sync = "failed"
        elif (
            row.expected_time_sets is not None
            and _normal_sets(getattr(state, "time_sets", None))
            == _normal_sets(row.expected_time_sets)
            and _normal_period(getattr(state, "period", None))
            == _normal_period(row.expected_period)
        ):
            row.sync = "in_sync"
        else:
            row.sync = "waiting"
        rows.append(row)
    return rows


# -- lift floors (specs/005-cgw-lift-gateway, research R7) -------------------------------

LIFT_FAR_PAST = "2000-01-01 00:00:00"
LIFT_FAR_FUTURE = "2099-12-31 23:00:00"


def floors_for(employee, board):
    """The union of the floors of ``board`` over all levels covering the employee."""
    return Resolver().floors(employee, board)


def lift_window(employee):
    """
    (begin, end) for the board, from the 004 validity dates. The board rounds
    down to the hour, so the end is the next midnight: the person stays valid
    through the whole of valid_to.
    """
    from datetime import timedelta

    current = validity(employee)
    if current.source == "off":
        return LIFT_FAR_PAST, LIFT_FAR_FUTURE
    begin = (
        f"{current.valid_from.isoformat()} 00:00:00"
        if current.valid_from
        else LIFT_FAR_PAST
    )
    end = (
        f"{(current.valid_to + timedelta(days=1)).isoformat()} 00:00:00"
        if current.valid_to
        else LIFT_FAR_FUTURE
    )
    return begin, end


def lift_people(board):
    """{user_id: employee} enrolled on the FaceID terminal(s) of the board's gateway."""
    from biometric.models import BiometricEmployees

    if not board.gateway_id:
        return {}
    mappings = BiometricEmployees.objects.filter(
        device_id__ebkn_terminal__gateway_id=board.gateway_id
    ).select_related("employee_id__employee_work_info")
    return {m.user_id: m.employee_id for m in mappings}


def non_lobby(board, doors):
    from biometric.models import LiftFloor

    lobby = set(
        LiftFloor.objects.filter(board=board, is_lobby=True).values_list(
            "door_id", flat=True
        )
    )
    return [d for d in doors if d not in lobby]


def direct_mode_warning(board, doors):
    """True when a direct-mode lift would open nothing (D32: one floor besides lobby)."""
    gateway = getattr(board, "gateway", None)
    return bool(
        gateway is not None
        and gateway.lift_mode == "direct"
        and len(non_lobby(board, doors)) > 1
    )


@dataclass
class LiftAccess:
    board: object
    user_id: str
    employee: object
    floors: list = field(default_factory=list)  # [(door_id, name, is_lobby)]
    begin: str = ""
    end: str = ""
    sync: str = "waiting"  # in_sync | waiting | failed
    reason: str = ""
    direct_warning: bool = False


def _lift_sync_state(board, user_id, doors, begin, end):
    from biometric.models import LiftUserState, LiftUserSync

    queued = LiftUserSync.objects.filter(board=board, user_id=user_id).first()
    state = LiftUserState.objects.filter(board=board, user_id=user_id).first()
    if queued is not None:
        if queued.attempts and queued.last_error:
            return "failed", queued.last_error
        return "waiting", ""
    if state is not None and state.result == "failed":
        return "failed", state.reason
    present = bool(doors)
    if state is None:
        return ("waiting", "") if present else ("in_sync", "")
    if present:
        same = (
            state.present
            and state.floors == doors
            and (state.begin, state.end) == (begin, end)
        )
    else:
        same = not state.present
    return ("in_sync", "") if same else ("waiting", "")


def describe_lift_board(board, resolver=None):
    """Every person enrolled behind the board's gateway, with floors and sync."""
    from biometric.models import LiftFloor

    resolver = resolver or Resolver()
    names = {f.door_id: f for f in LiftFloor.objects.filter(board=board)}
    rows = []
    for user_id, employee in sorted(
        lift_people(board).items(), key=lambda item: item[1].get_full_name()
    ):
        doors = resolver.floors(employee, board) if employee.is_active else []
        begin, end = lift_window(employee) if doors else ("", "")
        sync, reason = _lift_sync_state(board, user_id, doors, begin, end)
        rows.append(
            LiftAccess(
                board=board,
                user_id=user_id,
                employee=employee,
                floors=[
                    (
                        d,
                        names[d].name if d in names else str(d),
                        names[d].is_lobby if d in names else False,
                    )
                    for d in doors
                ],
                begin=begin,
                end=end,
                sync=sync,
                reason=reason,
                direct_warning=direct_mode_warning(board, doors),
            )
        )
    return rows


def describe_lift(employee):
    """Per lift board the employee can reach (enrolled behind its gateway)."""
    from biometric.models import LiftBoard

    resolver = Resolver()
    rows = []
    gateway_ids = set(
        ebkn_mappings([employee.pk])
        .exclude(device_id__ebkn_terminal__gateway__isnull=True)
        .values_list("device_id__ebkn_terminal__gateway_id", flat=True)
    )
    for board in (
        LiftBoard.objects.entire()
        .filter(gateway_id__in=gateway_ids, state="approved")
        .select_related("gateway")
    ):
        for row in describe_lift_board(board, resolver):
            if row.employee.pk == employee.pk:
                rows.append(row)
    return rows
