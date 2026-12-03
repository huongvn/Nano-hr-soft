"""
Forms for access control (specs/004-access-control, contracts/ui.md).

The schedule editor takes one line per weekday, e.g. "07:00-12:00, 13:00-19:00".
Levels save their assignments and are checked against the terminal limits in
the same transaction; any violation rolls the whole save back (research R4).
"""

import re

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy

from base.models import Company, Department
from biometric import access
from biometric.access_windows import (
    DAYS,
    WindowError,
    clean_week,
    day_name,
    format_minute,
    is_never,
    parse_minute,
)
from biometric.models import (
    AccessAssignment,
    AccessLevel,
    AccessSchedule,
    AccessValidityOverride,
    BiometricDevices,
)
from employee.models import Employee

RANGE_SPLIT = re.compile(r"\s*[-–—]\s*")


def format_day(windows):
    return ", ".join(f"{format_minute(s)}-{format_minute(e)}" for s, e in windows)


def parse_day(text, day):
    """'07:00-12:00, 13:00-19:00' -> [[420, 720], [780, 1140]]."""
    windows = []
    for part in (text or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        bounds = RANGE_SPLIT.split(part)
        try:
            if len(bounds) != 2:
                raise ValueError(part)
            windows.append([parse_minute(bounds[0]), parse_minute(bounds[1])])
        except ValueError as error:
            raise ValidationError(
                _("%(day)s: “%(text)s” is not a time range like 07:00-12:00.")
                % {"day": day_name(day), "text": part}
            ) from error
    return windows


class ScheduleForm(forms.ModelForm):
    never_warning = False
    confirm_never = forms.BooleanField(
        required=False,
        label=_lazy("Yes, this schedule allows no time at all"),
    )

    class Meta:
        model = AccessSchedule
        fields = ["name", "company_id"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        windows = self.instance.windows if self.instance.pk else {}
        for day in DAYS:
            self.fields[f"day_{day}"] = forms.CharField(
                required=False,
                label=day_name(day),
                initial=format_day(windows.get(str(day), [])),
                widget=forms.TextInput(
                    attrs={
                        "class": "oh-input w-100",
                        "placeholder": "07:00-12:00, 13:00-19:00",
                    }
                ),
            )
        self.fields["name"].widget.attrs.update({"class": "oh-input w-100"})
        self.fields["company_id"].widget.attrs.update({"class": "oh-select w-100"})
        self.fields["company_id"].required = False

    def day_fields(self):
        return [self[f"day_{day}"] for day in DAYS]

    def clean(self):
        cleaned = super().clean()
        # Each day is checked on its own, so its errors show next to its field.
        week, failed = {}, False
        for day in DAYS:
            field = f"day_{day}"
            try:
                windows = parse_day(cleaned.get(field), day)
                one_day = clean_week({str(day): windows})
                week[str(day)] = one_day[str(day)]
            except ValidationError as error:
                self.add_error(field, error.messages)
                failed = True
            except WindowError as error:
                self.add_error(field, error.messages)
                failed = True
        if failed:
            raise ValidationError(_("Some days need fixing: see the messages below."))
        if is_never(week) and not cleaned.get("confirm_never"):
            self.never_warning = True  # the template then shows the checkbox
            raise ValidationError(
                _(
                    "This schedule has no time window on any day: everyone on a "
                    "level using it would be refused at all times. Tick the "
                    "confirmation to save it anyway."
                )
            )
        self.instance.windows = week
        return cleaned


class LevelForm(forms.ModelForm):
    employees = forms.ModelMultipleChoiceField(
        queryset=Employee.objects.none(), required=False, label=_lazy("Employees")
    )
    departments = forms.ModelMultipleChoiceField(
        queryset=Department.objects.none(), required=False, label=_lazy("Departments")
    )
    companies = forms.ModelMultipleChoiceField(
        queryset=Company.objects.none(), required=False, label=_lazy("Companies")
    )

    class Meta:
        model = AccessLevel
        fields = ["name", "company_id", "schedule", "devices"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.problems = []
        self.fields["devices"].queryset = BiometricDevices.objects.filter(
            machine_type="ebkn"
        ).order_by("name")
        self.fields["devices"].label = _("Terminals")
        self.fields["schedule"].queryset = AccessSchedule.objects.all()
        self.fields["company_id"].required = False
        self.fields["employees"].queryset = Employee.objects.filter(
            is_active=True
        ).order_by("employee_first_name", "employee_last_name")
        self.fields["departments"].queryset = Department.objects.all().order_by(
            "department"
        )
        self.fields["companies"].queryset = Company.objects.all().order_by("company")
        for name in ("name",):
            self.fields[name].widget.attrs.update({"class": "oh-input w-100"})
        for name in ("company_id", "schedule"):
            self.fields[name].widget.attrs.update({"class": "oh-select w-100"})
        placeholders = {
            "devices": _("Choose terminals"),
            "employees": _("Choose employees"),
            "departments": _("Choose departments"),
            "companies": _("Choose companies"),
        }
        for name, placeholder in placeholders.items():
            self.fields[name].widget.attrs.update(
                {
                    "class": "oh-select oh-select-2 w-100",
                    "data-placeholder": placeholder,
                    # select2 sizes itself from this when the wizard step is hidden.
                    "style": "width: 100%",
                }
            )
        # "E2025040033", not "E2025040033 - ebkn".
        self.fields["devices"].label_from_instance = lambda device: device.name
        if self.instance.pk:
            current = self.instance.assignments.all()
            self.initial.update(
                employees=[a.employee_id for a in current if a.employee_id],
                departments=[a.department_id for a in current if a.department_id],
                companies=[a.company_id for a in current if a.company_id],
            )

    def clean_devices(self):
        devices = self.cleaned_data.get("devices")
        if not devices:
            raise ValidationError(_("Choose at least one terminal."))
        return devices

    def _sync_assignments(self, level):
        wanted = (
            {("employee", e.pk) for e in self.cleaned_data.get("employees") or []}
            | {("department", d.pk) for d in self.cleaned_data.get("departments") or []}
            | {("company", c.pk) for c in self.cleaned_data.get("companies") or []}
        )
        existing = {}
        for assignment in level.assignments.all():
            existing[(assignment.source, assignment.target.pk)] = assignment
        for key, assignment in existing.items():
            if key not in wanted:
                assignment.delete()
        for source, pk in wanted - set(existing):
            AccessAssignment.objects.create(level=level, **{f"{source}_id": pk})

    def save_checked(self):
        """
        Save the level and its assignments, then check the terminal limits.
        Returns the level, or None with ``self.problems`` set (nothing saved).
        """
        creating = self.instance.pk is None
        old_devices = (
            set()
            if creating
            else set(self.instance.devices.values_list("pk", flat=True))
        )
        try:
            with transaction.atomic():
                level = self.save()
                self._sync_assignments(level)
                devices = old_devices | {d.pk for d in self.cleaned_data["devices"]}
                problems = access.check_limits(devices=devices)
                if problems:
                    self.problems = problems
                    raise _Rollback()
        except _Rollback:
            if creating:
                self.instance.pk = None  # the row was rolled back
            return None
        return level


class _Rollback(Exception):
    pass


class OverrideForm(forms.ModelForm):
    class Meta:
        model = AccessValidityOverride
        fields = ["valid_from", "valid_to"]
        widgets = {
            "valid_from": forms.DateInput(
                attrs={"type": "date", "class": "oh-input w-100"}
            ),
            "valid_to": forms.DateInput(
                attrs={"type": "date", "class": "oh-input w-100"}
            ),
        }
