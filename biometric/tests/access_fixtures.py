"""Shared builders for the access-control tests (specs/004-access-control)."""

from datetime import date

from django.contrib.auth.models import Permission

from base.models import BiometricAttendance, Department
from biometric.models import (
    AccessAssignment,
    AccessLevel,
    AccessSchedule,
    BiometricEmployees,
    EbknTerminal,
)
from employee.models import EmployeeWorkInformation
from horilla.testkit.factories import make_company, make_employee, make_user

from .ebkn_fixtures import make_terminal

# A fixed "today" for every access test: Thursday 3 December 2026.
TODAY = date(2026, 12, 3)

OFFICE = {
    "0": [[420, 1140]],
    "1": [[420, 1140]],
    "2": [[420, 1140]],
    "3": [[420, 1140]],
    "4": [[420, 1140]],
    "5": [[420, 720]],
    "6": [],
}


def week(**days):
    """week(mon=[(420, 720)], sat=[...]) -> a full 7-day dict."""
    names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    return {
        str(i): [list(w) for w in days.get(name, [])] for i, name in enumerate(names)
    }


def make_schedule(name="Office hours", windows=None, company=None):
    return AccessSchedule.objects.create(
        name=name, windows=windows or OFFICE, company_id=company
    )


def make_level(name, schedule, devices, company=None):
    level = AccessLevel.objects.create(name=name, schedule=schedule, company_id=company)
    level.devices.set([d.device if hasattr(d, "device") else d for d in devices])
    return level


def assign(level, employee=None, department=None, company=None):
    return AccessAssignment.objects.create(
        level=level, employee=employee, department=department, company=company
    )


def enrol(terminal, employee, user_id):
    return BiometricEmployees.objects.create(
        device_id=terminal.device, user_id=str(user_id), employee_id=employee
    )


def set_work_dates(employee, joining=None, contract_end=None):
    EmployeeWorkInformation.objects.filter(employee_id=employee).update(
        date_joining=joining, contract_end_date=contract_end
    )


def grant(user, *codenames):
    for codename in codenames:
        user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="biometric", codename=codename
            )
        )
    return user


class AccessWorld:
    """
    One company with two departments, two approved EBKN terminals, three
    employees enrolled on both terminals, and users with and without the
    access-control permission.
    """

    def __init__(self, prefix="acc"):
        self.company = make_company(f"{prefix.upper()} Access Ltd")
        self.admin_dept = Department.objects.create(department=f"{prefix} Admin")
        self.admin_dept.company_id.add(self.company)
        self.store_dept = Department.objects.create(department=f"{prefix} Warehouse")
        self.store_dept.company_id.add(self.company)
        self.gate = make_terminal(
            f"{prefix}-GATE",
            state=EbknTerminal.STATE_APPROVED,
            company_id=self.company,
        )
        self.store = make_terminal(
            f"{prefix}-STORE",
            state=EbknTerminal.STATE_APPROVED,
            company_id=self.company,
        )
        self.lan = make_employee(
            company=self.company,
            email=f"lan@{prefix}.test",
            first_name="Lan",
            last_name="Trần",
            department=self.admin_dept,
            date_joining=date(2025, 1, 6),
        )
        self.minh = make_employee(
            company=self.company,
            email=f"minh@{prefix}.test",
            first_name="Minh",
            last_name="Lê",
            department=self.store_dept,
            date_joining=date(2025, 3, 1),
        )
        self.hoa = make_employee(
            company=self.company,
            email=f"hoa@{prefix}.test",
            first_name="Hoa",
            last_name="Phạm",
            department=self.admin_dept,
            date_joining=date(2024, 6, 1),
        )
        self.mappings = {}
        for user_id, employee in ((1, self.lan), (2, self.minh), (3, self.hoa)):
            for terminal in (self.gate, self.store):
                self.mappings[(terminal.pk, employee.pk)] = enrol(
                    terminal, employee, user_id
                )
        self.manager = grant(
            make_user(f"{prefix}-officer"),
            "manage_access_control",
            "view_biometricdevices",
        )
        self.viewer = grant(make_user(f"{prefix}-viewer"), "view_biometricdevices")
        self.nobody = make_user(f"{prefix}-nobody")
        for user in (self.manager, self.viewer, self.nobody):
            make_employee(
                company=self.company,
                email=f"{user.username}@{prefix}.test",
                first_name=user.username,
                user=user,
            )
        # The biometric screens sit behind Settings > Biometric attendance.
        for company in (None, self.company):
            BiometricAttendance.objects.update_or_create(
                company_id=company, defaults={"is_installed": True}
            )
