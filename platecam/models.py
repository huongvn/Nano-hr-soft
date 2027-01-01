"""
Models of the optional plate-camera module (specs/006-plate-cameras, data-model.md).
"""

from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from base.horilla_company_manager import HorillaCompanyManager
from base.models import Company
from employee.models import Employee
from horilla.models import HorillaModel
from platecam.addresses import mask_address
from platecam.decide import REASONS
from platecam.plates import EVENT_KINDS, clean_plate, normalise_plate

DIRECTION_IN, DIRECTION_OUT = "in", "out"
DIRECTIONS = [
    ("", _("Both / not set")),
    (DIRECTION_IN, _("In")),
    (DIRECTION_OUT, _("Out")),
]

# Waiting longer than this means the worker is stopped or cannot keep up.
DELAYED_AFTER = timedelta(minutes=2)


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
    direction = models.CharField(
        max_length=3,
        choices=DIRECTIONS,
        blank=True,
        default="",
        verbose_name=_("Direction"),
    )
    enabled = models.BooleanField(default=True, verbose_name=_("Enabled"))
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True, blank=True)
    last_test_message = models.CharField(max_length=255, blank=True, default="")

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Plate camera")
        verbose_name_plural = _("Plate cameras")
        ordering = ["name", "pk"]

    @property
    def display_address(self):
        """The address without any credentials (FR-017)."""
        return mask_address(self.address)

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


class PlateOcrSettings(HorillaModel):
    """
    How plates are read (FR-024). One row for the installation, because one worker
    serves every company; until it is saved the environment settings apply.
    """

    detector = models.CharField(
        max_length=200, blank=True, default="", verbose_name=_("Plate detector")
    )
    ocr_model = models.CharField(
        max_length=200, blank=True, default="", verbose_name=_("Reading model")
    )
    second_model = models.CharField(
        max_length=200, blank=True, default="", verbose_name=_("Second reading model")
    )
    photos = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        verbose_name=_("Photos per recognition"),
    )
    detection_confidence = models.PositiveSmallIntegerField(
        default=40,
        validators=[MinValueValidator(5), MaxValueValidator(95)],
        verbose_name=_("Detection confidence (%)"),
    )
    min_confidence = models.PositiveSmallIntegerField(
        default=70,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        verbose_name=_("Minimum reading confidence (%)"),
    )
    threads = models.PositiveSmallIntegerField(
        default=4,
        validators=[MinValueValidator(1), MaxValueValidator(32)],
        verbose_name=_("CPU threads"),
    )

    objects = models.Manager()

    class Meta:
        verbose_name = _("OCR settings")
        verbose_name_plural = _("OCR settings")

    @classmethod
    def load(cls):
        """The saved row, or an unsaved one holding the environment's values."""
        row = cls.objects.filter(pk=1).first()
        if row is None:
            limit = float(getattr(settings, "HORILLA_PLATE_OCR_MIN_CONFIDENCE", 0.7))
            row = cls(min_confidence=round(limit * 100))
        return row

    def save(self, *args, **kwargs):
        self.pk = 1
        if self._state.adding and type(self).objects.filter(pk=1).exists():
            self._state.adding = False
            self.created_at = type(self).objects.get(pk=1).created_at
        super().save(*args, **kwargs)

    def __str__(self):
        return str(_("OCR settings"))


class PlateCapture(models.Model):
    """One camera photo pulled for one FaceID recognition, plus its OCR result."""

    QUEUED, PULLING = "queued", "pulling"
    OCR_QUEUED, OCR_RUNNING = "ocr_queued", "ocr_running"
    MORE = "more"  # read, but waiting for another photo to settle it
    SAVED, NO_PLATE = "saved", "no_plate"
    OCR_UNAVAILABLE, FAILED, SKIPPED = "ocr_unavailable", "failed", "skipped"
    STATES = [
        (QUEUED, _("Waiting for photo")),
        (PULLING, _("Taking photo")),
        (OCR_QUEUED, _("Waiting for plate read")),
        (OCR_RUNNING, _("Reading plate")),
        (MORE, _("Reading plate")),
        (SAVED, _("Saved")),
        (NO_PLATE, _("No plate read")),
        (OCR_UNAVAILABLE, _("OCR unavailable")),
        (FAILED, _("Failed")),
        (SKIPPED, _("Skipped")),
    ]

    # Can the plate be relied on (specs/008-plate-accuracy)? Blank: no plate yet.
    ACCEPTED, CHECK, SETTLED = "accepted", "check", "settled"
    REVIEWS = [
        (ACCEPTED, _("Accepted")),
        (CHECK, _("Needs checking")),
        (SETTLED, _("Checked by a person")),
    ]
    RIGHT, WRONG, UNCLEAR = "right", "wrong", "unclear"
    SAMPLE_RESULTS = [
        (RIGHT, _("Right")),
        (WRONG, _("Wrong")),
        (UNCLEAR, _("Cannot tell")),
    ]

    camera = models.ForeignKey(
        PlateCamera,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="captures",
    )
    camera_name = models.CharField(max_length=100, blank=True, default="")
    # The way the camera watched at that time.
    direction = models.CharField(
        max_length=3, choices=DIRECTIONS, blank=True, default=""
    )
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
    review = models.CharField(max_length=8, choices=REVIEWS, blank=True, default="")
    review_reasons = models.JSONField(default=list, blank=True)
    # A plate registered to the employee, one character away.
    suggested_plate = models.CharField(max_length=64, blank=True, default="")
    # The system's own decision; stays when a person changes the plate.
    auto_accepted = models.BooleanField(default=False)
    sample_result = models.CharField(
        max_length=8, choices=SAMPLE_RESULTS, blank=True, default=""
    )
    photo_number = models.PositiveSmallIntegerField(default=1)  # which one is image
    photos_done = models.BooleanField(default=True)  # no more photos will come
    reading_round = models.PositiveSmallIntegerField(default=1)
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
            models.Index(
                fields=["event_at"],
                condition=Q(review="check"),
                name="platecam_cap_check",
            ),
        ]

    @property
    def event_kind_label(self):
        return dict(EVENT_KINDS).get(self.event_kind, self.event_kind)

    @property
    def needs_checking(self):
        return self.review == self.CHECK

    @property
    def reason_labels(self):
        """Why the plate was not accepted, as shown to users."""
        return [REASONS[code] for code in self.review_reasons if code in REASONS]

    @property
    def is_other_owner(self):
        """The plate is registered to somebody else than the recognised employee."""
        owner = self.vehicle.employee_id if self.vehicle else None
        return bool(owner and self.employee_id and owner != self.employee_id)

    @property
    def is_delayed(self):
        """Queued for so long that the worker is probably not running."""
        if self.state == self.QUEUED:
            since = self.created_at
        elif self.state == self.OCR_QUEUED:
            since = self.claimed_at or self.pulled_at or self.created_at
        else:
            return False
        return timezone.now() - since > DELAYED_AFTER

    def __str__(self):
        return f"{self.camera_name or '?'} – {self.plate or self.state}"


class PlatePhoto(models.Model):
    """A photo of a capture besides its ``image``; kept until the plate is settled."""

    capture = models.ForeignKey(
        PlateCapture, on_delete=models.CASCADE, related_name="more_photos"
    )
    number = models.PositiveSmallIntegerField()
    image = models.ImageField(upload_to="platecam/captures/%Y/%m/")
    taken_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(
                fields=["capture", "number"], name="platecam_photo_number"
            )
        ]

    def __str__(self):
        return f"{self.capture_id} – {self.number}"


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
    photo_number = models.PositiveSmallIntegerField(null=True, blank=True)
    # "Read again" starts a new round; only its readings decide.
    round = models.PositiveSmallIntegerField(default=1)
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
