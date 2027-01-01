"""
Plate-camera screens (specs/006-plate-cameras, contracts/ui.md).

Viewing needs ``attendance.view_attendance`` or ``biometric.manage_access_control``;
every write needs ``biometric.manage_access_control`` and is a POST.
"""

from datetime import datetime, time, timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, F, Min, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from biometric.models import EbknTerminal
from employee.models import Employee
from horilla.decorators import (
    any_permission_required,
    login_required,
    permission_required,
)
from platecam.decide import REASONS, judge_photo
from platecam.forms import (
    CameraForm,
    CorrectionForm,
    OcrSettingsForm,
    PairingForm,
    VehicleForm,
)
from platecam.models import (
    CameraPairing,
    PlateCamera,
    PlateCapture,
    PlateOcrSettings,
    PlateReading,
    PlateVehicle,
)
from platecam.ocr import OcrUnavailable, current_config, recognize_image
from platecam.plates import clean_plate, event_direction, match_vehicle, normalise_plate
from platecam.review import figures, settle
from platecam.snapshots import SnapshotError, fetch_snapshot
from platecam.wake import notify

VIEW = "attendance.view_attendance"
MANAGE = "biometric.manage_access_control"
EVENTS_PER_PAGE = 20  # each one shows several photos
SAMPLE_GOAL = 1000  # accepted plates checked before go-live (008, SC-001)
MATCH_FILTERS = ["matched", "unknown", "other", "check"]


def _view_or_manage():
    return any_permission_required([VIEW, MANAGE])


def _date_param(request, name):
    try:
        return datetime.strptime(
            (request.GET.get(name) or "").strip(), "%Y-%m-%d"
        ).date()
    except ValueError:
        return None


# -- captures ---------------------------------------------------------------------


def _one_per_event(query):
    """
    The first matching capture of every recognition, newest first. A capture whose
    recognition was deleted stands for itself.
    """
    first = (
        query.exclude(log=None)
        .order_by()
        .values("log")
        .annotate(first=Min("pk"))
        .values("first")
    )
    return (
        query.filter(Q(log=None) | Q(pk__in=first))
        .select_related("employee", "terminal__device", "log")
        .order_by("-event_at", "-pk")
    )


def _attach_photos(events):
    """
    Give every entry ``photos``, all captures of its recognition by camera, and
    ``way``, the direction they show.
    """
    photos = {}
    for capture in (
        PlateCapture.objects.filter(log__in=[e.log_id for e in events if e.log_id])
        .select_related("vehicle__employee")
        .order_by("camera_name", "pk")
    ):
        photos.setdefault(capture.log_id, []).append(capture)
    for event in events:
        event.photos = photos.get(event.log_id) or [event]
        event.way = event_direction(event.photos, event.employee_id)


@login_required
@_view_or_manage()
def captures(request):
    query = PlateCapture.objects.all()
    filters = {
        key: (request.GET.get(key) or "").strip()
        for key in ("employee", "plate", "camera", "match", "date_from", "date_to")
    }
    to_check = query.filter(review=PlateCapture.CHECK).count()
    tz = timezone.get_current_timezone()
    date_from = _date_param(request, "date_from")
    date_to = _date_param(request, "date_to")
    if date_from:
        query = query.filter(event_at__gte=datetime.combine(date_from, time.min, tz))
    if date_to:
        query = query.filter(
            event_at__lt=datetime.combine(date_to + timedelta(days=1), time.min, tz)
        )
    if filters["employee"].isdigit():
        query = query.filter(employee_id=int(filters["employee"]))
    if filters["plate"]:
        key = normalise_plate(filters["plate"])
        plate_query = Q(plate__icontains=filters["plate"])
        if key:
            plate_query |= Q(plate_key__icontains=key)
        query = query.filter(plate_query)
    if filters["camera"].isdigit():
        query = query.filter(camera_id=int(filters["camera"]))
    if filters["match"] == "matched":
        query = query.filter(vehicle__isnull=False)
    elif filters["match"] == "other":
        query = query.filter(
            vehicle__employee__isnull=False, employee__isnull=False
        ).exclude(vehicle__employee=F("employee"))
    elif filters["match"] == "unknown":
        query = query.filter(vehicle__isnull=True).exclude(
            Q(plate_key="") | Q(review=PlateCapture.CHECK)
        )
    elif filters["match"] == "check":
        query = query.filter(review=PlateCapture.CHECK)

    page = Paginator(_one_per_event(query), EVENTS_PER_PAGE).get_page(
        request.GET.get("page")
    )
    _attach_photos(page.object_list)
    query_copy = request.GET.copy()
    query_copy.pop("page", None)
    return render(
        request,
        "platecam/captures.html",
        {
            "page": page,
            "filters": filters,
            "query": query_copy.urlencode(),
            "cameras": PlateCamera.objects.all().order_by("name"),
            "employees": Employee.objects.filter(
                pk__in=PlateCapture.objects.exclude(employee=None).values("employee")
            ).order_by("employee_first_name", "employee_last_name"),
            "matches": MATCH_FILTERS,
            "to_check": to_check,
            "can_see_faces": request.user.has_perm(VIEW),
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


@login_required
@_view_or_manage()
def capture_detail(request, pk):
    capture = get_object_or_404(
        PlateCapture.objects.select_related(
            "camera", "employee", "vehicle", "terminal", "log"
        ),
        pk=pk,
    )
    _attach_photos([capture])
    return render(
        request,
        "platecam/capture.html",
        {
            "capture": capture,
            "readings": capture.readings.select_related("by_user"),
            "more_photos": capture.more_photos.all(),
            "correction_form": CorrectionForm(initial={"plate": capture.plate}),
            "vehicle_form": VehicleForm(
                initial={
                    "plate": capture.plate,
                    "company_id": capture.company_id_id,
                    "employee": capture.employee_id,
                }
            ),
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


@login_required
@permission_required(MANAGE)
@require_POST
def capture_correct(request, pk):
    capture = get_object_or_404(PlateCapture, pk=pk)
    form = CorrectionForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("Enter the plate number."))
        return redirect("platecam-capture", pk=pk)
    settle(capture, form.cleaned_data["plate"], request.user)
    messages.success(request, _("Plate saved."))
    return _next_page(request, pk)


def _next_page(request, pk):
    """Back to the list the plate was settled from, never to another site."""
    target = request.POST.get("next") or ""
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect("platecam-capture", pk=pk)


@login_required
@permission_required(MANAGE)
@require_POST
def capture_reread(request, pk):
    capture = get_object_or_404(PlateCapture, pk=pk)
    if not capture.image:
        messages.error(request, _("There is no photo to read."))
        return redirect("platecam-capture", pk=pk)
    PlateCapture.objects.filter(pk=pk).update(
        state=PlateCapture.OCR_QUEUED,
        photos_done=True,
        reading_round=F("reading_round") + 1,
        last_error="",
        claimed_at=timezone.now(),  # waiting since now, see is_delayed
    )
    notify()
    messages.success(request, _("Queued to read the plate again."))
    return redirect("platecam-capture", pk=pk)


@login_required
@permission_required(MANAGE)
@require_POST
def capture_add_vehicle(request, pk):
    capture = get_object_or_404(PlateCapture, pk=pk)
    if not capture.plate_key:
        messages.error(request, _("There is no plate to add."))
        return redirect("platecam-capture", pk=pk)
    form = VehicleForm(request.POST)
    if not form.is_valid():
        first = next(iter(form.errors.values()), [""])[0]
        messages.error(request, first)
        return redirect("platecam-capture", pk=pk)
    vehicle = form.save()
    capture.vehicle = match_vehicle(capture)
    capture.save(update_fields=["vehicle"])
    messages.success(request, _("Added to the vehicle registry."))
    return redirect("platecam-capture", pk=pk)


# -- accuracy ---------------------------------------------------------------------


def _period(request):
    """(captures, first day, last day) of the chosen period, 30 days at first."""
    last = _date_param(request, "date_to") or timezone.localdate()
    first = _date_param(request, "date_from") or last - timedelta(days=29)
    tz = timezone.get_current_timezone()
    found = PlateCapture.objects.filter(
        event_at__gte=datetime.combine(first, time.min, tz),
        event_at__lt=datetime.combine(last + timedelta(days=1), time.min, tz),
    )
    return found, first, last


@login_required
@_view_or_manage()
def accuracy(request):
    found, first, last = _period(request)
    return render(
        request,
        "platecam/accuracy.html",
        {
            "figures": figures(found),
            "first": first.isoformat(),
            "last": last.isoformat(),
            "goal": SAMPLE_GOAL,
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


@login_required
@permission_required(MANAGE)
def accuracy_sample(request):
    """A random accepted plate for a person to check; never one checked before."""
    found, first, last = _period(request)
    accepted = found.filter(auto_accepted=True).exclude(Q(image="") | Q(image=None))
    capture = accepted.filter(sample_result="").order_by("?").first()
    return render(
        request,
        "platecam/accuracy_sample.html",
        {
            "capture": capture,
            "figures": figures(found),
            "goal": SAMPLE_GOAL,
            "period": urlencode(
                {"date_from": first.isoformat(), "date_to": last.isoformat()}
            ),
        },
    )


@login_required
@permission_required(MANAGE)
@require_POST
def accuracy_mark(request, pk):
    capture = get_object_or_404(PlateCapture.objects.filter(auto_accepted=True), pk=pk)
    query = {
        name: request.GET[name]
        for name in ("date_from", "date_to")
        if _date_param(request, name)
    }
    again = redirect(f"{reverse('platecam-accuracy-sample')}?{urlencode(query)}")
    result = request.POST.get("result")
    read = capture.plate_raw
    if result == PlateCapture.UNCLEAR:
        PlateCapture.objects.filter(pk=capture.pk).update(sample_result=result)
    elif result == PlateCapture.RIGHT:
        settle(capture, read, request.user, sample=result)
    elif result == PlateCapture.WRONG:
        form = CorrectionForm(request.POST)
        plate = form.cleaned_data["plate"] if form.is_valid() else ""
        if not plate or normalise_plate(plate) == normalise_plate(read):
            messages.error(request, _("Enter the plate as it is on the photo."))
            return again
        settle(capture, plate, request.user, sample=result)
    return again


# -- cameras ----------------------------------------------------------------------


@login_required
@_view_or_manage()
def cameras(request):
    return render(
        request,
        "platecam/cameras.html",
        {
            "cameras": PlateCamera.objects.all().prefetch_related("pairings"),
            "form": CameraForm(),
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


@login_required
@permission_required(MANAGE)
@require_POST
def camera_add(request):
    form = CameraForm(request.POST)
    if form.is_valid():
        camera = form.save()
        messages.success(request, _("Camera added."))
        return redirect("platecam-camera", pk=camera.pk)
    messages.error(request, _("Please fix the errors below."))
    return render(
        request,
        "platecam/cameras.html",
        {
            "cameras": PlateCamera.objects.all().prefetch_related("pairings"),
            "form": form,
            "can_manage": True,
        },
        status=200,
    )


@login_required
@permission_required(MANAGE)
def ocr_settings(request):
    form = OcrSettingsForm(request.POST or None, instance=PlateOcrSettings.load())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("OCR settings saved. The next photo uses them."))
        return redirect("platecam-ocr-settings")
    return render(
        request,
        "platecam/ocr_settings.html",
        {"form": form, "one_way": _read_one_way()},
    )


def _read_one_way():
    """Why the last plate was read by one model only (FR-004), or ""."""
    last = (
        PlateReading.objects.filter(
            kind=PlateReading.KIND_OCR, photo_number__isnull=False
        )
        .order_by("-pk")
        .first()
    )
    return last.raw.get("missing", "") if last else ""


def _camera_context(request, camera, form=None, pairing_form=None):
    return {
        "camera": camera,
        "form": form or CameraForm(instance=camera),
        "pairings": camera.pairings.select_related("terminal__device").order_by(
            "terminal__serial_no", "event_kind"
        ),
        "pairing_form": pairing_form or PairingForm(camera=camera),
        "can_manage": request.user.has_perm(MANAGE),
    }


@login_required
@_view_or_manage()
def camera_detail(request, pk):
    camera = get_object_or_404(PlateCamera, pk=pk)
    return render(request, "platecam/camera.html", _camera_context(request, camera))


@login_required
@permission_required(MANAGE)
@require_POST
def camera_edit(request, pk):
    camera = get_object_or_404(PlateCamera, pk=pk)
    form = CameraForm(request.POST, instance=camera)
    if form.is_valid():
        form.save()
        messages.success(request, _("Camera saved."))
        return redirect("platecam-camera", pk=pk)
    return render(
        request,
        "platecam/camera.html",
        _camera_context(request, camera, form=form),
    )


@login_required
@permission_required(MANAGE)
@require_POST
def camera_toggle(request, pk):
    camera = get_object_or_404(PlateCamera, pk=pk)
    camera.enabled = not camera.enabled
    camera.save(update_fields=["enabled"])
    messages.success(
        request,
        _("Camera enabled.") if camera.enabled else _("Camera disabled."),
    )
    return redirect("platecam-camera", pk=pk)


@login_required
@permission_required(MANAGE)
@require_POST
def camera_delete(request, pk):
    camera = get_object_or_404(PlateCamera, pk=pk)
    camera.delete()
    messages.success(request, _("Camera deleted."))
    return redirect("platecam-cameras")


@login_required
@permission_required(MANAGE)
@require_POST
def camera_test(request, pk):
    camera = get_object_or_404(PlateCamera, pk=pk)
    now = timezone.now()
    ok, message = False, ""
    try:
        data = fetch_snapshot(camera)
    except SnapshotError as error:
        message = str(error)
    except Exception as error:  # pragma: no cover - defensive
        message = str(error)
    else:
        try:
            reading = recognize_image(data)
        except OcrUnavailable as error:
            ok = True
            message = _("Answered; OCR unavailable: %(why)s") % {"why": error}
        except Exception as error:
            ok = True
            message = _("Answered; plate read failed: %(why)s") % {"why": error}
        else:
            ok = True
            plate = clean_plate(reading.text)
            if plate:
                message = _("Answered; plate %(plate)s (%(conf).0f%%)") % {
                    "plate": plate,
                    "conf": float(reading.confidence or 0.0) * 100,
                }
                verdict = judge_photo(reading.ways, current_config().min_confidence)
                if verdict and not verdict.sure:
                    why = ", ".join(str(REASONS[code]) for code in verdict.reasons)
                    message += " · " + _("Needs checking: %(why)s") % {"why": why}
            else:
                message = _("Answered; no plate read.")
    PlateCamera.objects.filter(pk=pk).update(
        last_test_at=now,
        last_test_ok=ok,
        last_test_message=message[:255],
    )
    if ok:
        messages.success(request, message[:255])
    else:
        messages.error(request, message[:255])
    return redirect("platecam-camera", pk=pk)


# -- pairings ---------------------------------------------------------------------


@login_required
@permission_required(MANAGE)
@require_POST
def pairing_add(request, pk):
    camera = get_object_or_404(PlateCamera, pk=pk)
    form = PairingForm(request.POST, camera=camera)
    if form.is_valid():
        pairing = form.save(commit=False)
        pairing.camera = camera
        pairing.company_id = camera.company_id
        pairing.save()

        messages.success(request, _("Pairing added."))
        return redirect("platecam-camera", pk=pk)
    messages.error(request, _("The pairing could not be saved."))
    return render(
        request,
        "platecam/camera.html",
        _camera_context(request, camera, pairing_form=form),
    )


@login_required
@permission_required(MANAGE)
@require_POST
def pairing_toggle(request, pk):
    pairing = get_object_or_404(CameraPairing, pk=pk)
    pairing.enabled = not pairing.enabled
    pairing.save(update_fields=["enabled"])
    return redirect("platecam-camera", pk=pairing.camera_id)


@login_required
@permission_required(MANAGE)
@require_POST
def pairing_delete(request, pk):
    pairing = get_object_or_404(CameraPairing, pk=pk)
    camera_pk = pairing.camera_id
    pairing.delete()
    messages.success(request, _("Pairing removed."))
    return redirect("platecam-camera", pk=camera_pk)


# -- vehicle registry -------------------------------------------------------------


@login_required
@_view_or_manage()
def vehicles(request):
    query = PlateVehicle.objects.select_related("employee").annotate(
        n_captures=Count("captures")
    )
    search = (request.GET.get("q") or "").strip()
    if search:
        key = normalise_plate(search)
        wanted = Q(plate__icontains=search) | Q(note__icontains=search)
        if key:
            wanted |= Q(plate_key__icontains=key)
        # Every word must be in the owner's name: "Lan Nguyen" and "Nguyen Lan".
        owner = Q()
        for word in search.split():
            owner &= Q(employee__employee_first_name__icontains=word) | Q(
                employee__employee_last_name__icontains=word
            )
        query = query.filter(wanted | owner)
    return render(
        request,
        "platecam/vehicles.html",
        {
            "vehicles": query,
            "form": VehicleForm(),
            "search": search,
            "can_manage": request.user.has_perm(MANAGE),
        },
    )


@login_required
@permission_required(MANAGE)
@require_POST
def vehicle_add(request):
    form = VehicleForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(request, _("Vehicle added."))
        return redirect("platecam-vehicles")
    messages.error(request, _("The vehicle could not be saved."))
    return render(
        request,
        "platecam/vehicles.html",
        {
            "vehicles": PlateVehicle.objects.select_related("employee").annotate(
                n_captures=Count("captures")
            ),
            "form": form,
            "search": "",
            "can_manage": True,
        },
    )


@login_required
@permission_required(MANAGE)
def vehicle_edit(request, pk):
    vehicle = get_object_or_404(PlateVehicle, pk=pk)
    if request.method == "POST":
        form = VehicleForm(request.POST, instance=vehicle)
        if form.is_valid():
            form.save()
            messages.success(request, _("Vehicle saved."))
            return redirect("platecam-vehicles")
    else:
        form = VehicleForm(instance=vehicle)
    return render(
        request,
        "platecam/vehicle_form.html",
        {"vehicle": vehicle, "form": form},
    )


@login_required
@permission_required(MANAGE)
@require_POST
def vehicle_toggle(request, pk):
    vehicle = get_object_or_404(PlateVehicle, pk=pk)
    vehicle.enabled = not vehicle.enabled
    vehicle.save(update_fields=["enabled"])
    return redirect("platecam-vehicles")


@login_required
@permission_required(MANAGE)
@require_POST
def vehicle_delete(request, pk):
    vehicle = get_object_or_404(PlateVehicle, pk=pk)
    vehicle.delete()
    messages.success(request, _("Vehicle removed."))
    return redirect("platecam-vehicles")
