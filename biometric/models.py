# pylint: disable=too-few-public-methods
"""
This module contains Django models for managing biometric devices
and employee attendance within a company.
"""

import re
import uuid

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from base.horilla_company_manager import HorillaCompanyManager
from base.models import Company
from employee.models import Employee
from horilla.models import HorillaModel
from horilla_views.cbv_methods import render_template


def validate_schedule_time_format(value):
    """
    this method is used to validate the format of duration like fields.
    """
    if len(value) > 6:
        raise ValidationError(_("Invalid format, it should be HH:MM format"))
    try:
        hour, minute = value.split(":")
        hour = int(hour)
        minute = int(minute)
        if len(str(hour)) > 3 or minute not in range(60):
            raise ValidationError(_("Invalid time"))
        if hour == 0 and minute == 0:
            raise ValidationError(_("Both hour and minute cannot be zero"))
    except ValueError as error:
        raise ValidationError(_("Invalid format, it should be HH:MM format")) from error


class BiometricDevices(HorillaModel):
    """
    Model: BiometricDevices

    Represents a biometric device used for attendance tracking within a
    company. Each device can be of different types such as ZKTeco Biometric,
    Anviz Biometric, or Matrix COSEC Biometric.The model includes fields for
    device details, authentication credentials, scheduling information, and
    company association.
    """

    BIO_DEVICE_TYPE = [
        ("zk", _("ZKTeco / eSSL Biometric")),
        ("anviz", _("Anviz Biometric")),
        ("cosec", _("Matrix COSEC Biometric")),
        ("dahua", _("Dahua Biometric")),
        ("etimeoffice", _("e-Time Office")),
        ("ebkn", _("EBKN FaceID")),
    ]
    BIO_DEVICE_DIRECTION = [
        ("in", _("In Device")),
        ("out", _("Out Device")),
        ("alternate", _("Alternate In/Out Device")),
        ("system", _("System Direction(In/Out) Device")),
        # EBKN only (FR-007a): first recognition of the day in, last one out.
        ("first_last", _("First In / Last Out Device")),
    ]
    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    name = models.CharField(max_length=100, verbose_name=_("Name"))
    machine_type = models.CharField(
        max_length=18, choices=BIO_DEVICE_TYPE, null=True, verbose_name=_("Device Type")
    )
    machine_ip = models.CharField(
        max_length=150, null=True, blank=True, default="", verbose_name=_("Machine IP")
    )
    port = models.IntegerField(null=True, blank=True, verbose_name=_("Port No"))
    zk_password = models.CharField(
        max_length=100, null=True, blank=True, default="0", verbose_name=_("Password")
    )
    bio_username = models.CharField(
        max_length=100, null=True, blank=True, default="", verbose_name=_("Username")
    )
    bio_password = models.CharField(
        max_length=100, null=True, blank=True, verbose_name=_("Password")
    )
    anviz_request_id = models.CharField(
        max_length=200, null=True, blank=True, verbose_name=_("Request ID")
    )
    api_url = models.CharField(
        max_length=200, null=True, blank=True, verbose_name=_("API Url")
    )
    api_key = models.CharField(
        max_length=100, null=True, blank=True, verbose_name=_("API Key")
    )
    api_secret = models.CharField(
        max_length=100, null=True, blank=True, verbose_name=_("API Secret")
    )
    api_token = models.CharField(max_length=500, null=True, blank=True)
    api_expires = models.CharField(max_length=100, null=True, blank=True)
    is_live = models.BooleanField(default=False, verbose_name=_("Is Live"))
    is_scheduler = models.BooleanField(default=False, verbose_name=_("Is Scheduled"))
    scheduler_duration = models.CharField(
        null=True,
        default="00:00",
        max_length=10,
        validators=[validate_schedule_time_format],
    )
    last_fetch_date = models.DateField(null=True, blank=True)
    last_fetch_time = models.TimeField(null=True, blank=True)
    device_direction = models.CharField(
        max_length=50,
        choices=BIO_DEVICE_DIRECTION,
        default="system",
        verbose_name=_("Device Direction"),
    )
    company_id = models.ForeignKey(
        Company,
        null=True,
        editable=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )

    objects = HorillaCompanyManager()

    def __str__(self):
        return f"{self.name} - {self.machine_type}"

    def get_card_details(self):
        """
        return card details based on machine type
        """

        if self.machine_type in ["zk", "cosec"]:
            return (
                f"{_('Machine IP')} : {self.machine_ip}<br>{_('Port No')} : {self.port}"
            )
        elif self.machine_type == "anviz":
            return f"{_('API Url')} : {self.api_url}"
        elif self.machine_type == "ebkn":
            return render_template(
                "biometric/ebkn/card_details.html",
                {"terminal": getattr(self, "ebkn_terminal", None)},
            )
        else:
            return ""

    def render_live_capture_html(self):
        """
        live capture button
        """
        html = render_template(
            "biometric/live_capture.html",
            {
                "device": self,
            },
        )
        return html

    def render_actions_html(self):
        """
        actions buttons
        """
        html = render_template(
            "biometric/actions_html.html",
            {
                "device": self,
            },
        )

        return html

    def card_action(self):
        """
        render card data
        """
        return render_template(
            path="cbv/biometric_card_action.html",
            context={"device": self},
        )

    def archive_status(self):
        """
        archive status
        """
        if self.is_active:
            return _("Archive")
        else:
            return _("Un-Archive")

    def get_update_url(self):
        """
        This method to get update url
        """
        url = reverse_lazy("biometric-device-edit", kwargs={"pk": self.pk})
        return url

    def get_archive_url(self):
        """
        This method to get archive url
        """
        url = reverse_lazy("biometric-device-archive", kwargs={"device_id": self.pk})
        return url

    def get_fetch_url(self):
        """
        This method to get Fetch Logs url
        """
        url = reverse_lazy("biometric-device-fetch-logs", kwargs={"device_id": self.pk})
        return url

    def get_delete_url(self):
        """
        This method to get delete url
        """
        url = reverse_lazy("biometric-device-delete", kwargs={"device_id": self.pk})
        return url

    def get_machine_type(self):
        """
        return machine type from choices
        """

        return dict(self.BIO_DEVICE_TYPE).get(self.machine_type)

    def get_avatar(self):
        """
        Method will retun the api to the avatar or path to the profile image
        """
        url = f"https://ui-avatars.com/api/?name={self.name}&background=random"
        return url

    def clean(self, *args, **kwargs):
        super().clean(*args, **kwargs)
        required_fields = {}

        if self.machine_type in ("zk", "cosec", "dahua"):
            if not self.machine_ip:
                required_fields["machine_ip"] = _(
                    "The Machine IP is required for the selected biometric device."
                )
            if not self.port:
                required_fields["port"] = _(
                    "The Port Number is required for the selected biometric device."
                )

        if self.machine_type == "zk":
            if not self.zk_password:
                required_fields["zk_password"] = _(
                    "The password is required for ZKTeco Biometric Device."
                )
            else:
                try:
                    int(self.zk_password)
                except ValueError:
                    required_fields["zk_password"] = _(
                        "The password must be an integer (numeric) value for\
                            ZKTeco Biometric Device."
                    )

        if self.machine_type in ("cosec", "dahua"):
            if not self.bio_username:
                required_fields["bio_username"] = _(
                    "The Username is required for the selected biometric device."
                )
            if not self.bio_password:
                required_fields["bio_password"] = _(
                    "The Password is required for the selected biometric device."
                )

        if self.machine_type == "anviz":
            if not self.anviz_request_id:
                required_fields["anviz_request_id"] = _(
                    "The Request ID is required for the Anviz Biometric Device."
                )
            if not self.api_url:
                required_fields["api_url"] = _(
                    "The API URL is required for Anviz Biometric Device."
                )
            if not self.api_key:
                required_fields["api_key"] = _(
                    "The API Key is required for Anviz Biometric Device."
                )
            if not self.api_secret:
                required_fields["api_secret"] = _(
                    "The API Secret is required for Anviz Biometric Device."
                )
            if self.anviz_request_id and self.api_key and self.api_secret:
                payload = {
                    "header": {
                        "nameSpace": "authorize.token",
                        "nameAction": "token",
                        "version": "1.0",
                        "requestId": self.anviz_request_id,
                        "timestamp": "2022-10-21T07:39:07+00:00",
                    },
                    "payload": {"api_key": self.api_key, "api_secret": self.api_secret},
                }
                error = {
                    "header": {"nameSpace": "System", "name": "Exception"},
                    "payload": {"type": "AUTH_ERROR", "message": "AUTH_ERROR"},
                }
                try:
                    response = requests.post(
                        self.api_url,
                        json=payload,
                        timeout=10,
                    )
                    if response.status_code != 200:
                        raise ValidationError(
                            {f"API call failed with status code {response.status_code}"}
                        )

                    api_response = response.json()
                    if api_response == error:
                        raise ValidationError(
                            {
                                "api_url": _(
                                    "Authentication failed. Please check your API Url\
                                    , API Key and API Secret."
                                )
                            }
                        )

                    payload = api_response["payload"]
                    api_token = payload["token"]
                    api_expires = payload["expires"]
                    self.api_token = api_token
                    self.api_expires = api_expires
                except Exception as exc:
                    raise ValidationError(
                        {
                            "api_url": _(
                                "Authentication failed. Please check your API Url , API Key\
                                and API Secret."
                            )
                        }
                    ) from exc
        if required_fields:
            raise ValidationError(required_fields)

    class Meta:
        """
        Meta class to add additional options
        """

        verbose_name = _("Biometric Device")
        verbose_name_plural = _("Biometric Devices")


class BiometricEmployees(models.Model):
    """
    Model: BiometricEmployees

    Description:
    Represents the association between employees and biometric devices for
    attendance tracking within a company.Each entry in this model maps an
    employee to a specific biometric device.
    """

    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    uid = models.IntegerField(null=True, blank=True)
    ref_user_id = models.IntegerField(
        null=True, blank=True, validators=[MaxValueValidator(99999999)]
    )
    user_id = models.CharField(max_length=100, verbose_name=_("User ID"))
    dahua_card_no = models.CharField(max_length=100, null=True, blank=True)
    employee_id = models.ForeignKey(
        Employee, on_delete=models.CASCADE, verbose_name=_("Employee")
    )
    device_id = models.ForeignKey(
        BiometricDevices, on_delete=models.CASCADE, null=True, blank=True
    )
    objects = models.Manager()

    def __str__(self):
        return f"{self.employee_id} - {self.user_id} - {self.device_id}"

    class Meta:
        """
        Meta class to add additional options
        """

        verbose_name = _("Employee in Biometric Device")
        verbose_name_plural = _("Employees in Biometric Device")
        constraints = [
            # One terminal user ID belongs to one employee on a device. Rows
            # without a device are legacy and left alone.
            models.UniqueConstraint(
                fields=["device_id", "user_id"],
                condition=Q(device_id__isnull=False),
                name="biometric_unique_device_user_id",
            ),
        ]


class COSECAttendanceArguments(models.Model):
    """
    Model: COSECAttendanceArguments

    Description:
    Represents arguments related to attendance fetching for COSEC biometric
    devices within a company.This model stores information such as the last
    fetched roll-over count and sequence number for COSEC devices.
    """

    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    last_fetch_roll_ovr_count = models.CharField(max_length=100, null=True)
    last_fetch_seq_number = models.CharField(max_length=100, null=True)
    device_id = models.ForeignKey(
        BiometricDevices, on_delete=models.CASCADE, null=True, blank=True
    )
    objects = models.Manager()

    class Meta:
        verbose_name = _("COSEC Attendance Arguments")
        verbose_name_plural = _("COSEC Attendance Arguments")

    def __str__(self):
        return f"{self.device_id} - {self.last_fetch_roll_ovr_count} - {self.last_fetch_seq_number}"


# ---------------------------------------------------------------------------
# EBKN FaceID terminals (specs/002-ebkn-faceid/data-model.md)
# ---------------------------------------------------------------------------

EBKN_SERIAL_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def validate_ebkn_serial(value):
    """Serials end up in pages and URLs: allow a plain identifier only."""
    if not EBKN_SERIAL_RE.match(value or ""):
        raise ValidationError(
            _("Use 1-64 letters, digits, dot, dash or underscore."),
        )


class EbknTerminal(HorillaModel):
    """An EBKN FaceID terminal; extends a BiometricDevices row of type "ebkn"."""

    STATE_PENDING = "pending"
    STATE_APPROVED = "approved"
    STATE_BLOCKED = "blocked"
    STATES = [
        (STATE_PENDING, _("Waiting for approval")),
        (STATE_APPROVED, _("Approved")),
        (STATE_BLOCKED, _("Blocked")),
    ]

    device = models.OneToOneField(
        BiometricDevices,
        on_delete=models.CASCADE,
        related_name="ebkn_terminal",
        verbose_name=_("Device"),
    )
    serial_no = models.CharField(
        max_length=64,
        unique=True,
        validators=[validate_ebkn_serial],
        verbose_name=_("Serial number"),
    )
    state = models.CharField(
        max_length=10, choices=STATES, default=STATE_PENDING, verbose_name=_("State")
    )
    state_reason = models.CharField(max_length=255, blank=True, default="")
    # SHA-256 of the token issued at Register; the token itself is never stored.
    token_hash = models.CharField(max_length=64, blank=True, default="")
    connected = models.BooleanField(default=False)
    last_seen = models.DateTimeField(null=True, blank=True)
    last_ip = models.GenericIPAddressField(null=True, blank=True)
    device_clock = models.DateTimeField(null=True, blank=True)
    clock_checked_at = models.DateTimeField(null=True, blank=True)
    terminal_type = models.CharField(max_length=64, blank=True, default="")
    firmware = models.CharField(max_length=64, blank=True, default="")
    # Behind a Canopi Gateway (specs/005-cgw-lift-gateway): reached through
    # the gateway's socket; liveness comes from its ChildStatus reports.
    gateway = models.ForeignKey(
        "CgwGateway",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="fid_terminals",
        verbose_name=_("Gateway"),
    )
    online_via_gateway = models.BooleanField(default=False)
    child_firmware = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        verbose_name = _("EBKN terminal")
        verbose_name_plural = _("EBKN terminals")

    def __str__(self):
        return self.serial_no

    @property
    def status(self):
        """blocked / pending / online / offline (FR-012)."""
        if self.state == self.STATE_BLOCKED:
            return "blocked"
        if self.state == self.STATE_PENDING:
            return "pending"
        return "online" if self.connected else "offline"

    def get_status_display(self):
        return {
            "blocked": _("Blocked"),
            "pending": _("Waiting for approval"),
            "online": _("Online"),
            "offline": _("Offline"),
        }[self.status]

    @property
    def clock_drift(self):
        """Terminal clock minus server time when it was read, or None."""
        if not (self.device_clock and self.clock_checked_at):
            return None
        return self.device_clock - self.clock_checked_at

    @property
    def clock_drift_seconds(self):
        drift = self.clock_drift
        return None if drift is None else int(drift.total_seconds())

    @property
    def clock_drift_flagged(self):
        """More than 5 minutes off (spec edge case "wrong terminal clock")."""
        seconds = self.clock_drift_seconds
        return seconds is not None and abs(seconds) > 300

    @property
    def queued_changes(self):
        return self.user_syncs.count()

    @property
    def access_status(self):
        """Waiting pushes and the last failure, for the card (004 FR-014)."""
        from biometric.access_views import terminal_access_status

        return terminal_access_status(self)


class EbknLog(models.Model):
    """One recognition reported by a terminal."""

    SOURCE_LIVE = "live"
    SOURCE_REFETCH = "refetch"
    SOURCES = [(SOURCE_LIVE, _("Live")), (SOURCE_REFETCH, _("Fetched again"))]

    terminal = models.ForeignKey(
        EbknTerminal, on_delete=models.PROTECT, related_name="logs"
    )
    log_id = models.CharField(max_length=32, blank=True, default="")
    user_id = models.CharField(max_length=100, verbose_name=_("Terminal user ID"))
    punched_at = models.DateTimeField(verbose_name=_("Time"))
    verify_mode = models.CharField(max_length=32, blank=True, default="")
    attend_stat = models.CharField(max_length=32, blank=True, default="")
    action = models.CharField(max_length=32, blank=True, default="")
    trans_id = models.CharField(max_length=64, blank=True, default="")
    source = models.CharField(max_length=8, choices=SOURCES, default=SOURCE_LIVE)
    employee_id = models.ForeignKey(
        Employee,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ebkn_logs",
        verbose_name=_("Employee"),
    )
    applied = models.BooleanField(default=False)
    apply_error = models.TextField(blank=True, default="")
    snapshot = models.ImageField(
        upload_to="biometric/ebknlog/snapshot/%Y/%m/", null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("EBKN log")
        verbose_name_plural = _("EBKN logs")
        ordering = ["-punched_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["terminal", "log_id"],
                condition=~Q(log_id=""),
                name="biometric_ebknlog_unique_log_id",
            ),
            models.UniqueConstraint(
                fields=["terminal", "user_id", "punched_at"],
                name="biometric_ebknlog_unique_user_time",
            ),
        ]
        indexes = [
            models.Index(fields=["employee_id", "punched_at"]),
            models.Index(fields=["applied", "employee_id"]),
        ]

    def __str__(self):
        return f"{self.terminal} {self.user_id} {self.punched_at}"


class EbknUserSync(models.Model):
    """
    Queue row: make terminal user ``user_id`` correct on this terminal (FR-016).

    Keyed by the terminal user ID, as in the reference: when the mapping or
    the employee is gone, this row is what still says which user to delete.
    The desired state is read when the row is processed, so several edits
    while the terminal is offline collapse into one push of the end state.
    """

    terminal = models.ForeignKey(
        EbknTerminal, on_delete=models.CASCADE, related_name="user_syncs"
    )
    user_id = models.CharField(max_length=100)
    employee = models.ForeignKey(
        Employee,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ebkn_syncs",
    )
    with_photo = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["terminal", "user_id"],
                name="biometric_ebknusersync_unique_user",
            ),
        ]


class EbknUserState(models.Model):
    """Last push result for one mapping, shown in the UI."""

    RESULTS = [
        ("synced", _("Synced")),
        ("failed", _("Failed")),
        ("deleted", _("Deleted")),
    ]
    FACES = [
        ("none", _("No face")),
        ("accepted", _("Face accepted")),
        ("rejected", _("Face not accepted")),
    ]
    mapping = models.OneToOneField(
        BiometricEmployees, on_delete=models.CASCADE, related_name="ebkn_state"
    )
    synced_at = models.DateTimeField(null=True, blank=True)
    result = models.CharField(max_length=8, choices=RESULTS, blank=True, default="")
    face = models.CharField(max_length=8, choices=FACES, default="none")
    face_reason = models.CharField(max_length=255, blank=True, default="")
    photo_digest = models.CharField(max_length=64, blank=True, default="")
    # Access fields last accepted by the terminal (specs/004-access-control).
    time_sets = models.JSONField(default=list, blank=True)
    period = models.JSONField(default=dict, blank=True)


class EbknCommand(models.Model):
    """
    One admin action on a terminal. Rows are also the audit trail of every
    terminal action (FR-024): approve/block/unblock finish at once, the others
    run in the gateway.
    """

    SYNC_TIME = "sync_time"
    FETCH_LOGS = "fetch_logs"
    IMPORT_USERS = "import_users"
    APPROVE = "approve"
    BLOCK = "block"
    UNBLOCK = "unblock"
    READ_SETTING = "read_setting"
    SET_TIME_ZONE = "set_time_zone"
    RECALCULATE = "recalculate"
    READ_ACCESS = "read_access"
    KINDS = [
        (SYNC_TIME, _("Sync time")),
        (FETCH_LOGS, _("Fetch logs")),
        (IMPORT_USERS, _("Import users")),
        (APPROVE, _("Approve")),
        (BLOCK, _("Block")),
        (UNBLOCK, _("Unblock")),
        (READ_SETTING, _("Read setting")),
        (SET_TIME_ZONE, _("Set time zone")),
        (RECALCULATE, _("Recalculate attendance")),
        (READ_ACCESS, _("Read access settings")),
    ]
    RUNNABLE = (
        SYNC_TIME,
        FETCH_LOGS,
        IMPORT_USERS,
        READ_SETTING,
        SET_TIME_ZONE,
        READ_ACCESS,
    )
    STATUSES = [
        ("queued", _("Queued")),
        ("running", _("Running")),
        ("done", _("Done")),
        ("failed", _("Failed")),
    ]

    terminal = models.ForeignKey(
        EbknTerminal, on_delete=models.CASCADE, related_name="commands"
    )
    kind = models.CharField(max_length=16, choices=KINDS)
    args = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=8, choices=STATUSES, default="queued")
    result = models.JSONField(default=dict, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def finish(self, status, result=None):
        self.status = status
        self.result = result or {}
        self.finished_at = timezone.now()
        self.save(update_fields=["status", "result", "finished_at"])


class EbknUnknownAttempt(models.Model):
    """A connection from a serial nobody has added yet (FR-003)."""

    serial_no = models.CharField(
        max_length=64, unique=True, validators=[validate_ebkn_serial]
    )
    terminal_type = models.CharField(max_length=64, blank=True, default="")
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(default=timezone.now)
    last_ip = models.GenericIPAddressField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-last_seen"]


class EmployeeFacePhoto(HorillaModel):
    """
    The attendance face photo pushed to terminals (Q2 = B). Kept apart from
    the profile photo, which is never sent.
    """

    employee = models.OneToOneField(
        Employee,
        on_delete=models.CASCADE,
        related_name="face_photo",
        verbose_name=_("Employee"),
    )
    photo = models.ImageField(
        upload_to="biometric/employeefacephoto/photo/", verbose_name=_("Face photo")
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name = _("Attendance face photo")
        verbose_name_plural = _("Attendance face photos")
        permissions = [
            ("manage_face_enrolment", _("Can manage attendance face photos")),
        ]


# -- Access control (specs/004-access-control) --------------------------------


def _empty_week():
    return {str(day): [] for day in range(7)}


class AccessSchedule(HorillaModel):
    """
    A named weekly pattern of time windows. Vendor-neutral: weekdays are
    0 = Monday .. 6 = Sunday, windows are [start, end) in minutes of the day.
    """

    name = models.CharField(max_length=100, verbose_name=_("Name"))
    company_id = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )
    windows = models.JSONField(default=_empty_week, verbose_name=_("Time windows"))

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Access schedule")
        verbose_name_plural = _("Access schedules")
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_id", "name"], name="biometric_access_schedule_name"
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        from biometric.access_windows import WindowError, clean_week

        super().clean()
        try:
            self.windows = clean_week(self.windows)
        except WindowError as error:
            raise ValidationError({"windows": error.messages}) from error


class AccessLevel(HorillaModel):
    """A set of terminals that share one schedule."""

    name = models.CharField(max_length=100, verbose_name=_("Name"))
    company_id = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )
    schedule = models.ForeignKey(
        AccessSchedule,
        on_delete=models.PROTECT,
        related_name="levels",
        verbose_name=_("Schedule"),
    )
    devices = models.ManyToManyField(
        BiometricDevices,
        related_name="access_levels",
        verbose_name=_("Terminals"),
    )
    # Lift floors the level gives (specs/005-cgw-lift-gateway).
    floors = models.ManyToManyField(
        "LiftFloor",
        blank=True,
        related_name="access_levels",
        verbose_name=_("Lift floors"),
    )

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Access level")
        verbose_name_plural = _("Access levels")
        ordering = ["name"]
        permissions = [
            ("manage_access_control", _("Can manage access control")),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company_id", "name"], name="biometric_access_level_name"
            ),
        ]

    def __str__(self):
        return self.name


class AccessAssignment(HorillaModel):
    """Gives one access level to one employee, department or company."""

    SOURCE_EMPLOYEE = "employee"
    SOURCE_DEPARTMENT = "department"
    SOURCE_COMPANY = "company"

    level = models.ForeignKey(
        AccessLevel,
        on_delete=models.CASCADE,
        related_name="assignments",
        verbose_name=_("Access level"),
    )
    employee = models.ForeignKey(
        Employee,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="access_assignments",
        verbose_name=_("Employee"),
    )
    department = models.ForeignKey(
        "base.Department",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="access_assignments",
        verbose_name=_("Department"),
    )
    company = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="access_assignments",
        verbose_name=_("Company"),
    )

    objects = HorillaCompanyManager("level__company_id")

    class Meta:
        verbose_name = _("Access assignment")
        verbose_name_plural = _("Access assignments")
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        employee__isnull=False,
                        department__isnull=True,
                        company__isnull=True,
                    )
                    | Q(
                        employee__isnull=True,
                        department__isnull=False,
                        company__isnull=True,
                    )
                    | Q(
                        employee__isnull=True,
                        department__isnull=True,
                        company__isnull=False,
                    )
                ),
                name="biometric_access_assignment_one_target",
            ),
            models.UniqueConstraint(
                fields=["level", "employee"],
                condition=Q(employee__isnull=False),
                name="biometric_access_assignment_employee",
            ),
            models.UniqueConstraint(
                fields=["level", "department"],
                condition=Q(department__isnull=False),
                name="biometric_access_assignment_department",
            ),
            models.UniqueConstraint(
                fields=["level", "company"],
                condition=Q(company__isnull=False),
                name="biometric_access_assignment_company",
            ),
        ]

    @property
    def source(self):
        if self.employee_id:
            return self.SOURCE_EMPLOYEE
        if self.department_id:
            return self.SOURCE_DEPARTMENT
        return self.SOURCE_COMPANY

    @property
    def target(self):
        return self.employee or self.department or self.company

    def __str__(self):
        return f"{self.level} → {self.target}"


class AccessValidityOverride(HorillaModel):
    """Replaces an employee's Work Information dates on the terminals."""

    employee = models.OneToOneField(
        Employee,
        on_delete=models.CASCADE,
        related_name="access_validity",
        verbose_name=_("Employee"),
    )
    valid_from = models.DateField(null=True, blank=True, verbose_name=_("Valid from"))
    valid_to = models.DateField(null=True, blank=True, verbose_name=_("Valid to"))

    objects = HorillaCompanyManager("employee__employee_work_info__company_id")

    class Meta:
        verbose_name = _("Access validity override")
        verbose_name_plural = _("Access validity overrides")

    def __str__(self):
        return f"{self.employee}: {self.valid_from or '…'} – {self.valid_to or '…'}"

    def clean(self):
        super().clean()
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValidationError(
                {"valid_to": _("“Valid to” cannot be before “Valid from”.")}
            )


class AccessControlSetting(HorillaModel):
    """Per company: whether validity dates are sent to the terminals (FR-011a)."""

    company_id = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name="access_control_setting",
        verbose_name=_("Company"),
    )
    validity_enabled = models.BooleanField(
        default=False, verbose_name=_("Validity dates on terminals")
    )

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Access control setting")
        verbose_name_plural = _("Access control settings")

    def __str__(self):
        return f"{self.company_id}: {self.validity_enabled}"


class EbknAccessZone(models.Model):
    """
    One access time zone held by a terminal (research R1). Gateway
    bookkeeping, like EbknUserSync: numbers stay stable while users need them.
    """

    ANY_TIME = 0
    NEVER = 1

    terminal = models.ForeignKey(
        EbknTerminal, on_delete=models.CASCADE, related_name="access_zones"
    )
    number = models.PositiveSmallIntegerField()
    key = models.CharField(max_length=64)
    sections = models.JSONField(default=list)
    reserved = models.BooleanField(default=False)
    pushed = models.BooleanField(default=False)
    in_use = models.BooleanField(default=True)
    last_error = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["terminal", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["terminal", "number"], name="biometric_ebkn_zone_number"
            ),
            models.UniqueConstraint(
                fields=["terminal", "key"], name="biometric_ebkn_zone_key"
            ),
            models.CheckConstraint(
                condition=Q(number__lte=49), name="biometric_ebkn_zone_range"
            ),
        ]

    def __str__(self):
        return f"{self.terminal} zone {self.number}"


# -- Canopi Gateway (specs/005-cgw-lift-gateway) ------------------------------

DEVICE_STATES = [
    ("pending", _("Waiting for approval")),
    ("approved", _("Approved")),
    ("blocked", _("Blocked")),
]


class CgwGateway(HorillaModel):
    """A Canopi Gateway box: one socket carrying a FaceID terminal and a lift."""

    STATE_PENDING, STATE_APPROVED, STATE_BLOCKED = "pending", "approved", "blocked"
    LIFT_MODES = [("enable", _("Enable")), ("direct", _("Direct"))]

    serial = models.CharField(max_length=32, unique=True, verbose_name=_("Serial"))
    name = models.CharField(max_length=100, blank=True, verbose_name=_("Name"))
    company_id = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )
    state = models.CharField(max_length=8, choices=DEVICE_STATES, default="pending")
    state_reason = models.CharField(max_length=255, blank=True, default="")
    token_hash = models.CharField(max_length=64, blank=True, default="")
    connected = models.BooleanField(default=False)
    last_seen = models.DateTimeField(null=True, blank=True)
    last_ip = models.GenericIPAddressField(null=True, blank=True)
    firmware = models.CharField(max_length=64, blank=True, default="")
    status = models.JSONField(default=dict, blank=True)
    status_at = models.DateTimeField(null=True, blank=True)
    lift_mode = models.CharField(
        max_length=8, choices=LIFT_MODES, blank=True, default=""
    )

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Canopi gateway")
        verbose_name_plural = _("Canopi gateways")
        ordering = ["name", "serial"]

    def __str__(self):
        return self.name or self.serial


class LiftBoard(HorillaModel):
    """A lift controller board (type 61) behind a gateway."""

    gateway = models.ForeignKey(
        CgwGateway,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lift_boards",
        verbose_name=_("Gateway"),
    )
    serial = models.CharField(max_length=40, unique=True, verbose_name=_("Serial"))
    device_key = models.CharField(max_length=16, blank=True, default="")
    name = models.CharField(max_length=100, blank=True, verbose_name=_("Name"))
    company_id = models.ForeignKey(
        Company,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        verbose_name=_("Company"),
    )
    state = models.CharField(max_length=8, choices=DEVICE_STATES, default="pending")
    state_reason = models.CharField(max_length=255, blank=True, default="")
    online = models.BooleanField(default=False)
    last_seen = models.DateTimeField(null=True, blank=True)
    firmware = models.CharField(max_length=64, blank=True, default="")
    # The board's own answers, read from the board page (contract §4.2).
    board_info = models.JSONField(default=dict, blank=True)
    board_info_at = models.DateTimeField(null=True, blank=True)
    board_entries = models.JSONField(default=list, blank=True)
    entries_at = models.DateTimeField(null=True, blank=True)

    objects = HorillaCompanyManager()

    class Meta:
        verbose_name = _("Lift board")
        verbose_name_plural = _("Lift boards")
        ordering = ["name", "serial"]

    def __str__(self):
        return self.name or self.serial


class LiftFloor(models.Model):
    """One floor (door) of a lift board."""

    board = models.ForeignKey(
        LiftBoard, on_delete=models.CASCADE, related_name="floors"
    )
    door_id = models.PositiveSmallIntegerField(verbose_name=_("Floor number"))
    name = models.CharField(max_length=60, verbose_name=_("Name"))
    is_lobby = models.BooleanField(default=False, verbose_name=_("Lobby"))

    class Meta:
        ordering = ["board", "door_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["board", "door_id"], name="biometric_lift_floor_door"
            ),
            models.CheckConstraint(
                condition=Q(door_id__gte=1, door_id__lte=64),
                name="biometric_lift_floor_range",
            ),
        ]

    def __str__(self):
        return f"{self.board} – {self.name}"


class LiftUserSync(models.Model):
    """Queue row: make lift user ``user_id`` (cardSN) correct on this board."""

    board = models.ForeignKey(
        LiftBoard, on_delete=models.CASCADE, related_name="user_syncs"
    )
    user_id = models.CharField(max_length=100)
    employee = models.ForeignKey(
        Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    version = models.PositiveIntegerField(default=1)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["board", "user_id"], name="biometric_lift_sync_user"
            ),
        ]


class LiftUserState(models.Model):
    """What the board last accepted for one lift user."""

    RESULTS = [
        ("synced", _("Synced")),
        ("failed", _("Failed")),
        ("removed", _("Removed")),
    ]
    board = models.ForeignKey(
        LiftBoard, on_delete=models.CASCADE, related_name="user_states"
    )
    user_id = models.CharField(max_length=100)
    employee = models.ForeignKey(
        Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    floors = models.JSONField(default=list, blank=True)
    begin = models.CharField(max_length=19, blank=True, default="")
    end = models.CharField(max_length=19, blank=True, default="")
    present = models.BooleanField(default=False)
    result = models.CharField(max_length=8, choices=RESULTS, blank=True, default="")
    reason = models.CharField(max_length=255, blank=True, default="")
    synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["board", "user_id"], name="biometric_lift_state_user"
            ),
        ]


class LiftEvent(models.Model):
    """A lift-open result (LiftOpen) or a raw board log (LiftLog)."""

    KIND_OPEN, KIND_LOG = "open", "log"
    KINDS = [(KIND_OPEN, _("Lift open")), (KIND_LOG, _("Board log"))]

    board = models.ForeignKey(
        LiftBoard, on_delete=models.CASCADE, related_name="events"
    )
    kind = models.CharField(max_length=4, choices=KINDS)
    trans_id = models.BigIntegerField()
    time = models.DateTimeField()
    user_id = models.CharField(max_length=100, blank=True, default="")
    employee = models.ForeignKey(
        Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    floors = models.JSONField(default=list, blank=True)
    trigger = models.CharField(max_length=16, blank=True, default="")
    result = models.CharField(max_length=16, blank=True, default="")
    reason = models.CharField(max_length=40, blank=True, default="")
    alarm_code = models.SmallIntegerField(null=True, blank=True)
    fid_log_id = models.CharField(max_length=32, blank=True, default="")
    latency_ms = models.IntegerField(null=True, blank=True)
    raw = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-time"]
        constraints = [
            models.UniqueConstraint(
                fields=["board", "trans_id"], name="biometric_lift_event_trans"
            ),
        ]
        indexes = [
            models.Index(fields=["board", "time"], name="biometric_lift_ev_board_t"),
            models.Index(fields=["employee", "time"], name="biometric_lift_ev_emp_t"),
        ]


class GwAlert(models.Model):
    """An alert raised by a gateway; open until acknowledged."""

    gateway = models.ForeignKey(
        CgwGateway, on_delete=models.CASCADE, related_name="alerts"
    )
    trans_id = models.BigIntegerField()
    code = models.CharField(max_length=40)
    detail = models.TextField(blank=True, default="")
    time = models.DateTimeField()
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-time"]
        constraints = [
            models.UniqueConstraint(
                fields=["gateway", "trans_id"], name="biometric_gw_alert_trans"
            ),
        ]


class CgwCommand(models.Model):
    """A gateway action; also the audit trail of approvals."""

    GET_STATUS, SET_CONFIG, REBOOT = "get_status", "set_config", "reboot"
    READ_BOARD, READ_ENTRIES = "read_board", "read_entries"
    KINDS = [
        (GET_STATUS, _("Refresh status")),
        (SET_CONFIG, _("Lift settings")),
        (REBOOT, _("Restart")),
        (READ_BOARD, _("Read board info")),
        (READ_ENTRIES, _("Read entries")),
        ("approve", _("Approve")),
        ("block", _("Block")),
        ("unblock", _("Unblock")),
        ("approve_child", _("Approve device")),
        ("block_child", _("Block device")),
        ("unblock_child", _("Unblock device")),
    ]
    RUNNABLE = (GET_STATUS, SET_CONFIG, REBOOT, READ_BOARD, READ_ENTRIES)
    STATUSES = [
        ("queued", _("Queued")),
        ("running", _("Running")),
        ("done", _("Done")),
        ("failed", _("Failed")),
    ]

    gateway = models.ForeignKey(
        CgwGateway, on_delete=models.CASCADE, related_name="commands"
    )
    kind = models.CharField(max_length=16, choices=KINDS)
    args = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=8, choices=STATUSES, default="queued")
    result = models.JSONField(default=dict, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def finish(self, status, result=None):
        self.status = status
        self.result = result or {}
        self.finished_at = timezone.now()
        self.save(update_fields=["status", "result", "finished_at"])
