"""Forms for the plate-camera app (specs/006-plate-cameras, contracts/ui.md)."""

from django import forms
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy

from base.models import Company
from biometric.models import EbknTerminal
from employee.models import Employee
from platecam.addresses import split_credentials
from platecam.models import CameraPairing, PlateCamera, PlateOcrSettings, PlateVehicle
from platecam.ocr import (
    LIBRARY_DETECTORS,
    LIBRARY_MODELS,
    OcrUnavailable,
    build_config,
    check_config,
    default_names,
    same_model,
    volume_files,
)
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
            "direction",
            "enabled",
        ]
        widgets = {
            "name": _input(),
            "mode": forms.Select(attrs={"class": "oh-select w-100"}),
            "address": _input(),
            "username": _input(attrs={"autocomplete": "off"}),
            "direction": forms.Select(attrs={"class": "oh-select w-100"}),
        }
        help_texts = {
            "direction": _lazy(
                "The way vehicles go in front of this camera. The camera that reads a "
                "plate decides the direction shown in Captures. When one FaceID "
                "terminal serves both ways, pair both cameras with Recognition."
            )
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
        if self.instance.pk:
            self.initial["address"] = self.instance.display_address

    def clean_address(self):
        address = self.cleaned_data["address"].strip()
        if self.instance.pk and address == self.instance.display_address:
            return self.instance.address  # shown masked and left unchanged
        return address

    def clean(self):
        cleaned = super().clean()
        address, username, password = split_credentials(cleaned.get("address"))
        if username:
            cleaned["address"] = address
            cleaned["username"] = username
            cleaned["password"] = password
        if self.instance.pk and not cleaned.get("password"):
            cleaned["password"] = self.instance.password
        if not cleaned.get("password"):
            cleaned["password"] = ""
        return cleaned


def _model_choices(default, files, library, current):
    """Default, files of the model volume, library models; the saved one stays listed."""
    choices = [("", _("Default (%(name)s)") % {"name": default})]
    if current and current not in files and current not in library:
        choices.append((current, _("%(name)s (file missing)") % {"name": current}))
    if files:
        choices.append((_("In the model folder (offline)"), [(n, n) for n in files]))
    choices.append(
        (_("Download on first use (needs internet)"), [(n, n) for n in library])
    )
    return choices


def _number(label, lowest, highest, help_text):
    return forms.IntegerField(
        label=label,
        min_value=lowest,
        max_value=highest,
        help_text=help_text,
        widget=forms.NumberInput(attrs={"class": "oh-input w-100"}),
    )


class OcrSettingsForm(forms.ModelForm):
    detector = forms.ChoiceField(
        required=False,
        label=_lazy("Plate detector"),
        widget=forms.Select(attrs={"class": "oh-select w-100"}),
        help_text=_lazy("Finds where the plate is in the photo."),
    )
    ocr_model = forms.ChoiceField(
        required=False,
        label=_lazy("Reading model"),
        widget=forms.Select(attrs={"class": "oh-select w-100"}),
        help_text=_lazy("Reads the characters of the plate that was found."),
    )
    second_model = forms.ChoiceField(
        required=False,
        label=_lazy("Second reading model"),
        widget=forms.Select(attrs={"class": "oh-select w-100"}),
        help_text=_lazy(
            "Reads the same plate again. A plate is accepted only when both models "
            "read the same; all others need checking."
        ),
    )
    photos = _number(
        _lazy("Photos per recognition"),
        1,
        5,
        _lazy(
            "Taken 0.3 seconds apart. More photos help against glare, but the reading "
            "takes longer."
        ),
    )

    # Explicit limits: HorillaModel.clean_fields() skips the model's validators.
    detection_confidence = _number(
        _lazy("Detection confidence (%)"),
        5,
        95,
        _lazy("Lower finds more plates but also more things that are not plates."),
    )
    min_confidence = _number(
        _lazy("Minimum reading confidence (%)"),
        1,
        100,
        _lazy(
            "Plates read with less need checking and are not matched to a vehicle. "
            "Photos already read do not change."
        ),
    )
    threads = _number(
        _lazy("CPU threads"),
        1,
        32,
        _lazy(
            "4 is usually fastest. More threads can be slower and slow down "
            "everything else on the server."
        ),
    )

    class Meta:
        model = PlateOcrSettings
        fields = [
            "detector",
            "ocr_model",
            "second_model",
            "photos",
            "detection_confidence",
            "min_confidence",
            "threads",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names, files = default_names(), volume_files()
        for index, (name, library) in enumerate(
            (
                ("detector", LIBRARY_DETECTORS),
                ("ocr_model", LIBRARY_MODELS),
                ("second_model", LIBRARY_MODELS),
            )
        ):
            self.fields[name].choices = _model_choices(
                names[index],
                files[min(index, 1)],  # both reading models are OCR files
                library,
                getattr(self.instance, name),
            )

    def clean(self):
        cleaned = super().clean()
        # The limits stay editable while an unchanged model cannot be loaded.
        models = {"detector", "ocr_model", "second_model"}
        if not self.errors and models & set(self.changed_data):
            config = build_config(PlateOcrSettings(**cleaned))
            if same_model(config.model, config.second_model):
                raise forms.ValidationError(
                    _("Choose two different models: the same one agrees with itself.")
                )
            try:
                missing = check_config(config)
                if missing:
                    raise OcrUnavailable(missing)
            except OcrUnavailable as error:
                raise forms.ValidationError(
                    _("Not saved: these models cannot be used. %(why)s")
                    % {"why": error}
                ) from error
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
