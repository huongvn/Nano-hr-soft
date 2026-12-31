"""Forms for the plate-camera app (specs/006-plate-cameras, contracts/ui.md)."""

from django import forms
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy

from base.models import Company
from biometric.models import EbknTerminal
from employee.models import Employee
from platecam.models import CameraPairing, PlateCamera, PlateVehicle
from platecam.plates import clean_plate, normalise_plate


def _input(attrs=None):
    return forms.TextInput(attrs={"class": "oh-input w-100", **(attrs or {})})


class CameraForm(forms.ModelForm):
    password = forms.CharField(
        required=False,
        label=_lazy("Password"),
        widget=forms.PasswordInput(
            attrs={"class": "oh-input w-100", "autocomplete": "new-password"},
            render_value=False,
        ),
        help_text=_lazy("Leave blank to keep the current password."),
    )

    class Meta:
        model = PlateCamera
        fields = [
            "name",
            "company_id",
            "mode",
            "address",
            "username",
            "password",
            "enabled",
        ]
        widgets = {
            "name": _input(),
            "mode": forms.Select(attrs={"class": "oh-select w-100"}),
            "address": _input(),
            "username": _input(attrs={"autocomplete": "off"}),
        }
        labels = {
            "address": _lazy(
                "Address (ONVIF device-service URL, RTSP URL, or HTTP snapshot URL)"
            )
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company_id"].queryset = Company.objects.all().order_by("company")
        self.fields["company_id"].widget.attrs.update({"class": "oh-select w-100"})
        self.fields["company_id"].required = False

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk and not cleaned.get("password"):
            cleaned["password"] = self.instance.password
        if not cleaned.get("password"):
            cleaned["password"] = ""
        return cleaned


class PairingForm(forms.ModelForm):
    class Meta:
        model = CameraPairing
        fields = ["terminal", "event_kind", "window_start", "window_end", "enabled"]
        widgets = {
            "terminal": forms.Select(attrs={"class": "oh-select w-100"}),
            "event_kind": forms.Select(attrs={"class": "oh-select w-100"}),
            "window_start": forms.TimeInput(
                attrs={"class": "oh-input w-100", "type": "time"}
            ),
            "window_end": forms.TimeInput(
                attrs={"class": "oh-input w-100", "type": "time"}
            ),
        }

    def __init__(self, *args, camera=None, **kwargs):
        super().__init__(*args, **kwargs)
        if camera is not None:
            self.instance.camera = camera
            self.instance.company_id = camera.company_id
        query = EbknTerminal.objects.select_related("device").order_by("serial_no")
        if camera is not None and camera.company_id_id:
            query = query.filter(device__company_id=camera.company_id_id)
        self.fields["terminal"].queryset = query
        self.fields["terminal"].label_from_instance = (
            lambda terminal: f"{terminal.serial_no} · {terminal.device.name}"
        )

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("window_start"), cleaned.get("window_end")
        if (start is None) != (end is None):
            self.add_error(
                "window_end" if start is not None else "window_start",
                _("Set both window times, or leave both empty."),
            )
        terminal = cleaned.get("terminal")
        kind = cleaned.get("event_kind")
        camera = self.instance.camera if self.instance.camera_id else None
        if camera is not None and terminal is not None and kind:
            duplicate = CameraPairing.objects.entire().filter(
                camera=camera, terminal=terminal, event_kind=kind
            )
            if self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise forms.ValidationError(
                    _("This camera is already paired with that FaceID event.")
                )
        return cleaned


class VehicleForm(forms.ModelForm):
    class Meta:
        model = PlateVehicle
        fields = ["plate", "company_id", "employee", "note", "enabled"]
        widgets = {
            "plate": _input(attrs={"placeholder": "30A-123.45"}),
            "company_id": forms.Select(attrs={"class": "oh-select w-100"}),
            "employee": forms.Select(attrs={"class": "oh-select w-100"}),
            "note": _input(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company_id"].queryset = Company.objects.all().order_by("company")
        self.fields["company_id"].required = False
        self.fields["employee"].queryset = Employee.objects.filter(
            is_active=True
        ).order_by("employee_first_name", "employee_last_name")
        self.fields["employee"].required = False

    def clean_plate(self):
        plate = clean_plate(self.cleaned_data.get("plate"))
        if not plate:
            raise forms.ValidationError(_("Enter the plate number."))
        return plate

    def clean(self):
        cleaned = super().clean()
        plate = cleaned.get("plate")
        if plate:
            key = normalise_plate(plate)
            duplicate = PlateVehicle.objects.entire().filter(
                company_id=cleaned.get("company_id"), plate_key=key
            )
            if self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error(
                    "plate",
                    _("This plate is already in the registry for this company."),
                )
        return cleaned


class CorrectionForm(forms.Form):
    plate = forms.CharField(
        max_length=32,
        label=_lazy("Plate"),
        widget=forms.TextInput(attrs={"class": "oh-input w-100"}),
    )

    def clean_plate(self):
        plate = clean_plate(self.cleaned_data.get("plate"))
        if not plate:
            raise forms.ValidationError(_("Enter the plate number."))
        return plate
