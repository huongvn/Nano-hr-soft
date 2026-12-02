# pylint: disable=too-few-public-methods
"""
Module containing forms for managing biometric devices and associated data.

This module provides Django forms for creating and managing biometric devices,
employee biometric data, COSEC users, and related configurations.
"""

from django import forms
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils.translation import gettext_lazy as _

from base.forms import Form, ModelForm
from base.methods import reload_queryset
from employee.models import Employee
from horilla.horilla_middlewares import _thread_locals
from horilla_widgets.forms import default_select_option_template

from .models import (
    BiometricDevices,
    BiometricEmployees,
    EbknTerminal,
    EbknUnknownAttempt,
    validate_ebkn_serial,
)


class BiometricDeviceForm(ModelForm):
    """
    Form for creating and updating biometric device configurations.

    This form is used to create and update biometric device configurations.
    It includes fields for specifying the device name, IP address, TCP communication port,
    and other relevant settings. Additionally, it excludes fields related to scheduler
    settings and device activation status.
    """

    cols = {
        "name": 12,
        "machine_type": 12,
        "machine_ip": 12,
        "port": 12,
        "cosec_username": 12,
        "cosec_password": 12,
        "anviz_request_id": 12,
        "api_url": 12,
        "api_key": 12,
        "api_secret": 12,
        "ebkn_serial_no": 12,
    }

    class Meta:
        """
        Meta class to add additional options
        """

        model = BiometricDevices
        fields = "__all__"
        exclude = [
            "is_scheduler",
            "scheduler_duration",
            "last_fetch_date",
            "last_fetch_time",
            "is_active",
        ]
        widgets = {
            "machine_type": forms.Select(
                attrs={
                    "id": "machineTypeInput",
                    "onchange": "machineTypeChange($(this))",
                }
            ),
            "bio_password": forms.TextInput(
                attrs={
                    "class": "oh-input oh-input--password w-100",
                    "type": "password",
                }
            ),
        }

    ebkn_serial_no = forms.CharField(
        required=False,
        max_length=64,
        label=_("Serial number"),
        help_text=_("As shown in the terminal's system information menu."),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        company_widget = self.fields["company_id"].widget
        if isinstance(company_widget, forms.Select):
            company_widget.option_template_name = default_select_option_template
        terminal = (
            getattr(self.instance, "ebkn_terminal", None) if self.instance.pk else None
        )
        if terminal is not None:
            self.fields["ebkn_serial_no"].initial = terminal.serial_no
        else:
            # "Add" from the unknown-terminals panel passes the serial along.
            request = getattr(_thread_locals, "request", None)
            serial = request.GET.get("ebkn_serial") if request else None
            if serial and not self.is_bound:
                self.fields["ebkn_serial_no"].initial = serial
                self.fields["machine_type"].initial = "ebkn"
                self.fields["name"].initial = serial

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("machine_type") != "ebkn":
            if cleaned.get("device_direction") == "first_last":
                # Only the EBKN path knows this mode; other brands would drop punches.
                self.add_error(
                    "device_direction",
                    _(
                        "First In / Last Out is available for EBKN FaceID terminals only."
                    ),
                )
            return cleaned
        serial = (cleaned.get("ebkn_serial_no") or "").strip()
        if not serial:
            self.add_error(
                "ebkn_serial_no", _("The serial number is required for EBKN FaceID.")
            )
            return cleaned
        try:
            validate_ebkn_serial(serial)
        except forms.ValidationError as error:
            self.add_error("ebkn_serial_no", error)
            return cleaned
        taken = EbknTerminal.objects.filter(serial_no=serial)
        if self.instance.pk:
            taken = taken.exclude(device=self.instance)
        if taken.exists():
            self.add_error(
                "ebkn_serial_no", _("Another device already uses this serial number.")
            )
        cleaned["ebkn_serial_no"] = serial
        # EBKN terminals dial in: no address or credentials to keep.
        for field in ("machine_ip", "zk_password", "bio_username", "bio_password"):
            cleaned[field] = ""
        cleaned["port"] = None
        return cleaned

    def save(self, commit=True):
        device = super().save(commit=commit)
        if commit and device.machine_type == "ebkn":
            serial = self.cleaned_data["ebkn_serial_no"]
            terminal = EbknTerminal.objects.filter(device=device).first()
            if terminal is None:
                EbknTerminal.objects.create(device=device, serial_no=serial)
            elif terminal.serial_no != serial:
                # A different terminal: whatever the old one proved is void.
                EbknTerminal.objects.filter(pk=terminal.pk).update(
                    serial_no=serial,
                    state=EbknTerminal.STATE_PENDING,
                    state_reason="",
                    token_hash="",
                    connected=False,
                )
            EbknUnknownAttempt.objects.filter(serial_no=serial).delete()
        return device


class EmployeeFacePhotoForm(Form):
    """Upload or replace an attendance face photo (Q2 = B)."""

    photo = forms.ImageField(
        label=_("Face photo"),
        help_text=_("Frontal face, good light, nothing covering the face."),
    )

    def clean_photo(self):
        from biometric.ebkn import faces

        photo = self.cleaned_data["photo"]
        try:
            faces.prepare(photo.read())
        except faces.FaceImageError as error:
            raise forms.ValidationError(str(error)) from error
        finally:
            photo.seek(0)
        return photo


class EbknRecalculateForm(Form):
    """Date range for recalculating first-in/last-out attendance (FR-007c)."""

    begin = forms.DateField(
        label=_("From"), widget=forms.DateInput(attrs={"type": "date"})
    )
    end = forms.DateField(label=_("To"), widget=forms.DateInput(attrs={"type": "date"}))
    use_current_shift = forms.BooleanField(
        required=False,
        label=_("Use each employee's current shift"),
        help_text=_(
            "Tick when shifts were missing or wrong on those days. Unticked, each "
            "day keeps the shift recorded on it (or takes the current one if it had none)."
        ),
    )

    MAX_DAYS = 62

    def clean(self):
        cleaned = super().clean()
        begin, end = cleaned.get("begin"), cleaned.get("end")
        if begin and end:
            if end < begin:
                raise forms.ValidationError(_("The end date is before the start date."))
            if (end - begin).days >= self.MAX_DAYS:
                raise forms.ValidationError(
                    _("Recalculate at most %(days)s days at a time.")
                    % {"days": self.MAX_DAYS}
                )
        return cleaned


class EbknFetchLogsForm(Form):
    """Date range for re-fetching an EBKN terminal's logs (FR-011)."""

    begin = forms.DateField(
        label=_("From"), widget=forms.DateInput(attrs={"type": "date"})
    )
    end = forms.DateField(label=_("To"), widget=forms.DateInput(attrs={"type": "date"}))

    MAX_DAYS = 31

    def clean(self):
        cleaned = super().clean()
        begin, end = cleaned.get("begin"), cleaned.get("end")
        if begin and end:
            if end < begin:
                raise forms.ValidationError(_("The end date is before the start date."))
            if (end - begin).days >= self.MAX_DAYS:
                raise forms.ValidationError(
                    _("Fetch at most %(days)s days at a time.")
                    % {"days": self.MAX_DAYS}
                )
        return cleaned


class BiometricDeviceSchedulerForm(ModelForm):
    """
    Form for updating the scheduler duration of a biometric device.

    This form is used to update the scheduler duration of a biometric
    device to fetch attendance data.
    It includes a field for entering the scheduler duration in the format HH:MM.
    """

    cols = {"scheduler_duration": 12}

    class Meta:
        """
        Meta class to add additional options
        """

        model = BiometricDevices
        fields = ["scheduler_duration"]
        labels = {
            "scheduler_duration": _("Interval duration"),
        }


class EmployeeBiometricAddForm(Form):
    """
    Form for adding employees to a biometric device.

    This form allows administrators to add employees to a biometric device
    for biometric authentication. It includes a field for selecting employees from
    a queryset and ensures that only active employees not already associated with
    a 'zk' type biometric device are available for selection.
    """

    employee_ids = forms.ModelMultipleChoiceField(
        queryset=Employee.objects.all(),
        widget=forms.SelectMultiple(),
        label=_("Employees"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = getattr(_thread_locals, "request")
        self.device_id = (
            self.request.resolver_match.kwargs.get("device_id", None)
            if self.request.resolver_match
            else None
        )
        self.device = BiometricDevices.find(self.device_id)
        zk_employee_ids = BiometricEmployees.objects.filter(
            device_id=self.device
        ).values_list("employee_id", flat=True)
        self.fields["employee_ids"].queryset = Employee.objects.filter(
            is_active=True
        ).exclude(id__in=zk_employee_ids)


class CosecUserAddForm(Form):
    """
    Form for adding users to a COSEC biometric device.

    This form allows administrators to add multiple users to a COSEC biometric device
    for biometric authentication. It includes a field for selecting users from
    a queryset and ensures that only active users not already associated with
    a 'cosec' type biometric device are available for selection.
    """

    employee_ids = forms.ModelMultipleChoiceField(
        queryset=Employee.objects.all(),
        widget=forms.SelectMultiple(),
        label=_("Employees"),
    )

    def __init__(self, *args, device_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        cosec_employee_ids = BiometricEmployees.objects.filter(
            device_id=device_id
        ).values_list("employee_id", flat=True)
        self.fields["employee_ids"].queryset = Employee.objects.filter(
            is_active=True
        ).exclude(id__in=cosec_employee_ids)


class COSECUserForm(Form):
    """
    Form for adding or updating users in a COSEC biometric device.

    This form allows administrators to add or update users in a COSEC biometric
    device. It includes fields for specifying the user's name, whether the user
    is active, whether the user is a VIP user, whether validity is enabled for
    the user, the validity end date, and whether to bypass finger-based
    authentication for the user. It provides validation to ensure that the
    name does not exceed 15 characters and that the validity end date is
    provided when validity is enabled.
    """

    name = forms.CharField(
        label=_("Employee Name"),
        help_text=_("15 characters max."),
        widget=forms.TextInput(attrs={"class": "oh-input w-100"}),
    )
    user_active = forms.BooleanField(
        initial=False,
        required=False,
        widget=forms.CheckboxInput(),
    )
    vip = forms.BooleanField(
        initial=False,
        required=False,
        widget=forms.CheckboxInput(),
    )
    validity_enable = forms.BooleanField(
        initial=False,
        required=False,
        widget=forms.CheckboxInput(),
    )
    validity_end_date = forms.DateField(
        required=False,
        widget=forms.DateInput(
            attrs={"type": "date", "class": "oh-input w-100 form-control"}
        ),
    )
    by_pass_finger = forms.BooleanField(
        initial=False,
        required=False,
        widget=forms.CheckboxInput(),
    )

    def clean(self):
        cleaned_data = super().clean()
        if len(cleaned_data["name"]) > 15:
            raise forms.ValidationError(
                _("Maximum 15 characters allowed for Name in COSEC Biometric Device")
            )
        if cleaned_data["validity_enable"]:
            if cleaned_data.get("validity_end_date") is None:
                raise forms.ValidationError(
                    _(
                        "When the Validity field is enabled, a Validity End Date is required."
                    )
                )


class DahuaUserForm(Form):
    """
    This form is used to map a Horilla employee to a user entry on a Dahua biometric device.
    """

    CARD_STATUS_CHOICES = [
        (0, "Normal"),
        (1 << 0, "Reported for loss"),
        (1 << 1, "Canceled"),
        (1 << 2, "Frozen"),
        (1 << 3, "Arrearage"),
        (1 << 4, "Overdue"),
        (1 << 5, "Pre-arrearage (The door still can be unlocked with a voice prompt)"),
    ]
    CARD_TYPE_CHOICES = [
        (0, "Ordinary card"),
        (1, "VIP card"),
        (2, "Guest card"),
        (3, "Patrol card"),
        (4, "Blocklist card"),
        (5, "Duress card"),
    ]
    employee = forms.ModelChoiceField(
        queryset=Employee.objects.all(),
        widget=forms.Select(),
        label=_("Employee"),
    )
    card_no = forms.CharField(max_length=50, required=True, label=_("Card Number"))
    user_id = forms.CharField(max_length=50, required=True, label=_("User ID"))
    card_status = forms.ChoiceField(
        choices=CARD_STATUS_CHOICES,
        required=False,
        label=_("Card Status"),
        initial=0,
    )
    card_type = forms.ChoiceField(
        choices=CARD_TYPE_CHOICES, required=False, label=_("Card Type")
    )
    password = forms.CharField(max_length=50, required=False, label=_("Password"))
    forms.DateTimeField(
        widget=forms.DateTimeInput(
            attrs={"class": "oh-input w-100", "type": "datetime-local"}
        ),
    )
    valid_date_start = forms.DateTimeField(
        required=False,
        label=_("Valid Date Start"),
        widget=forms.DateTimeInput(
            attrs={"class": "oh-input w-100", "type": "datetime-local"}
        ),
    )
    valid_date_end = forms.DateTimeField(
        required=False,
        label=_("Valid Date End"),
        widget=forms.DateTimeInput(
            attrs={"class": "oh-input w-100", "type": "datetime-local"}
        ),
    )

    def __init__(self, *args, **kwargs):
        self.request = getattr(_thread_locals, "request")
        self.device_id = (
            self.request.resolver_match.kwargs.get("device_id", None)
            if self.request.resolver_match
            else None
        )
        super().__init__(*args, **kwargs)
        reload_queryset(self.fields)
        self.fields["employee"].widget.attrs.update(
            {
                "hx-include": "#dahuaBiometricUserForm",
                "hx-target": "#id_user_id",
                "hx-swap": "outerHTML",
                "hx-trigger": "change",
                "hx-get": "/biometric/find-employee-badge-id",
            }
        )

    def as_p(self):
        """
        Render the form fields as HTML table rows with Bootstrap styling.
        """

        context = {"form": self}
        table_html = render_to_string("normal_form.html", context)
        return table_html

    def clean(self):
        cleaned_data = super().clean()
        device = None
        error_fields = {}
        card_no = cleaned_data.get("card_no")
        user_id = cleaned_data.get("user_id")

        if self.device_id:
            device = BiometricDevices.find(self.device_id)

        if card_no and device:
            if BiometricEmployees.objects.filter(
                dahua_card_no=card_no, device_id=device
            ).exists():
                error_fields["card_no"] = _("This Card Number already exists.")

        if user_id and device:
            if BiometricEmployees.objects.filter(
                user_id=user_id, device_id=device
            ).exists():
                error_fields["user_id"] = _("This User ID already exists.")

        if error_fields:
            raise forms.ValidationError(error_fields)

        return cleaned_data


class MapBioUsers(ModelForm):
    """
    Form for mapping biometric users to Horilla employees.

    This form is used to associate a biometric user (from a biometric device) with
    an employee in the Horilla system.
    """

    class Meta:
        """
        Meta class to add additional options
        """

        model = BiometricEmployees
        fields = ["employee_id", "user_id"]

    def __init__(self, *args, **kwargs):
        self.request = getattr(_thread_locals, "request")
        self.device_id = (
            self.request.resolver_match.kwargs.get("device_id", None)
            if self.request.resolver_match
            else None
        )
        super().__init__(*args, **kwargs)
        if self.device_id:
            already_mapped_employees = BiometricEmployees.objects.filter(
                device_id=self.device_id
            ).values_list("employee_id", flat=True)
            self.fields["employee_id"].queryset = Employee.objects.exclude(
                Q(id__in=already_mapped_employees) | Q(is_active=False)
            )
        self.fields["user_id"].required = True

    def as_p(self):
        """
        Render the form fields as HTML table rows with Bootstrap styling.
        """

        context = {"form": self}
        table_html = render_to_string("normal_form.html", context)
        return table_html

    def clean(self):
        cleaned_data = super().clean()
        user_id = cleaned_data.get("user_id")
        user_id_label = self.fields["user_id"].label or "User ID"
        if self.device_id and user_id:
            if BiometricEmployees.objects.filter(
                user_id=user_id, device_id=self.device_id
            ).exists():
                raise forms.ValidationError(
                    {
                        "user_id": _(
                            "This biometric %(label)s is already mapped with an employee"
                        )
                        % {"label": user_id_label}
                    }
                )

        return cleaned_data
