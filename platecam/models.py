"""
Models of the optional plate-camera module (specs/006-plate-cameras, data-model.md).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from base.horilla_company_manager import HorillaCompanyManager
from base.models import Company
from employee.models import Employee
from horilla.models import HorillaModel
from platecam.plates import EVENT_KINDS, clean_plate, normalise_plate


class PlateCamera(HorillaModel):
    """A camera looking at a lane's license plates, reached by ONVIF/RTSP/HTTP."""

    MODE_ONVIF, MODE_RTSP, MODE_HTTP = "onvif", "rtsp", "http"
    MODES = [
        (MODE_ONVIF, _("ONVIF")),
        (MODE_RTSP, _("RTSP")),
        (MODE_HTTP, _("HTTP snapshot")),
    ]

    name = models.CharField(max_length=100, verbose_name=_("Name"))
    company_id = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )
    mode = models.CharField(
        max_length=8, choices=MODES, default=MODE_HTTP, verbose_name=_("Mode")
    )
    address = models.CharField(max_length=500, verbose_name=_("Address"))
    username = models.CharField(max_length=100, blank=True, default="")
    password = models.CharField(max_length=255, blank=True, default="")
    enabled = models.BooleanField(default=True, verbose_name=_("Enabled"))
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True, blank=True)
    last_test_message = models.CharField(max_length=255, blank=True, default="")

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Plate camera")
        verbose_name_plural = _("Plate cameras")
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class CameraPairing(HorillaModel):
    """Links a plate camera to a FaceID event (terminal + event kind)."""

    camera = models.ForeignKey(
        PlateCamera,
        on_delete=models.CASCADE,
        related_name="pairings",
        verbose_name=_("Camera"),
    )
    terminal = models.ForeignKey(
        "biometric.EbknTerminal",
        on_delete=models.CASCADE,
        related_name="plate_pairings",
        verbose_name=_("FaceID terminal"),
    )
    event_kind = models.CharField(
        max_length=16,
        choices=EVENT_KINDS,
        default="recognition",
        verbose_name=_("FaceID event"),
    )
    enabled = models.BooleanField(default=True, verbose_name=_("Enabled"))
    window_start = models.TimeField(null=True, blank=True, verbose_name=_("From"))
    window_end = models.TimeField(null=True, blank=True, verbose_name=_("To"))
    company_id = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Camera pairing")
        verbose_name_plural = _("Camera pairings")
        ordering = ["camera", "terminal", "event_kind", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["camera", "terminal", "event_kind"],
                name="platecam_pairing_unique",
            )
        ]

    def save(self, *args, **kwargs):
        if self.camera_id:
            self.company_id = self.camera.company_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.camera} – {self.terminal} ({self.event_kind})"


class PlateVehicle(HorillaModel):
    """A vehicle registry entry: a plate linked to the employee who drives it."""

    company_id = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )
    plate = models.CharField(max_length=32, verbose_name=_("Plate"))
    plate_key = models.CharField(max_length=32, editable=False, db_index=True)
    employee = models.ForeignKey(
        Employee,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="plate_vehicles",
        verbose_name=_("Employee"),
    )
    note = models.CharField(
        max_length=200, blank=True, default="", verbose_name=_("Note")
    )
    enabled = models.BooleanField(default=True, verbose_name=_("Enabled"))

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Vehicle")
        verbose_name_plural = _("Vehicle registry")
        ordering = ["plate_key", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_id", "plate_key"],
                name="platecam_vehicle_company_plate",
            )
        ]

    def save(self, *args, **kwargs):
        self.plate = clean_plate(self.plate)
        self.plate_key = normalise_plate(self.plate)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.plate


class PlateCapture(models.Model):
    """One camera photo pulled for one FaceID recognition, plus its OCR result."""

    QUEUED, PULLING = "queued", "pulling"
    OCR_QUEUED, OCR_RUNNING = "ocr_queued", "ocr_running"
    SAVED, NO_PLATE = "saved", "no_plate"
    OCR_UNAVAILABLE, FAILED, SKIPPED = "ocr_unavailable", "failed", "skipped"
    STATES = [
        (QUEUED, _("Waiting for photo")),
        (PULLING, _("Taking photo")),
        (OCR_QUEUED, _("Waiting for plate read")),
        (OCR_RUNNING, _("Reading plate")),
        (SAVED, _("Saved")),
        (NO_PLATE, _("No plate read")),
        (OCR_UNAVAILABLE, _("OCR unavailable")),
        (FAILED, _("Failed")),
        (SKIPPED, _("Skipped")),
    ]

    camera = models.ForeignKey(
        PlateCamera,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="captures",
    )
    camera_name = models.CharField(max_length=100, blank=True, default="")
    company_id = models.ForeignKey(
        Company, null=True, blank=True, on_delete=models.PROTECT
    )
    log = models.ForeignKey(
        "biometric.EbknLog",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="plate_captures",
    )
    terminal = models.ForeignKey(
        "biometric.EbknTerminal",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="plate_captures",
    )
    terminal_serial = models.CharField(max_length=100, blank=True, default="")
    employee = models.ForeignKey(
        Employee,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="plate_captures",
    )
    event_kind = models.CharField(max_length=16, blank=True, default="")
    event_at = models.DateTimeField()
    state = models.CharField(max_length=16, choices=STATES, default=QUEUED)
    image = models.ImageField(
        upload_to="platecam/captures/%Y/%m/", null=True, blank=True
    )
    crop = models.ImageField(upload_to="platecam/crops/%Y/%m/", null=True, blank=True)
    plate_raw = models.CharField(max_length=64, blank=True, default="")
    plate = models.CharField(max_length=64, blank=True, default="")
    plate_key = models.CharField(max_length=64, blank=True, default="", db_index=True)
    confidence = models.FloatField(null=True, blank=True)
    ocr_model = models.CharField(max_length=100, blank=True, default="")
    low_confidence = models.BooleanField(default=False)
    several_plates = models.BooleanField(default=False)
    vehicle = models.ForeignKey(
        PlateVehicle,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="captures",
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")
    claimed_at = models.DateTimeField(null=True, blank=True)
    pulled_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    corrected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = HorillaCompanyManager()

    class Meta:
        ordering = ["-event_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["camera", "log"],
                condition=Q(log__isnull=False),
                name="platecam_capture_camera_log",
            )
        ]
        indexes = [
            models.Index(fields=["state", "event_at"], name="platecam_cap_state"),
            models.Index(fields=["company_id", "event_at"], name="platecam_cap_comp"),
        ]

    def __str__(self):
        return f"{self.camera_name or '?'} – {self.plate or self.state}"


class PlateReading(models.Model):
    """One OCR reading or manual correction of a capture (append-only history)."""

    KIND_OCR, KIND_MANUAL = "ocr", "manual"
    KINDS = [(KIND_OCR, _("OCR")), (KIND_MANUAL, _("Manual correction"))]

    capture = models.ForeignKey(
        PlateCapture, on_delete=models.CASCADE, related_name="readings"
    )
    kind = models.CharField(max_length=8, choices=KINDS)
    plate = models.CharField(max_length=64, blank=True, default="")
    plate_key = models.CharField(max_length=64, blank=True, default="")
    confidence = models.FloatField(null=True, blank=True)
    model_version = models.CharField(max_length=100, blank=True, default="")
    raw = models.JSONField(default=dict, blank=True)
    by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["at", "pk"]
