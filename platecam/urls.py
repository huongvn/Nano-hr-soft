"""URL routes of the plate-camera module (specs/006-plate-cameras)."""

from django.urls import path

from platecam import views

urlpatterns = [
    path("captures/", views.captures, name="platecam-captures"),
    path("captures/<int:pk>/", views.capture_detail, name="platecam-capture"),
    path(
        "captures/<int:pk>/correct/",
        views.capture_correct,
        name="platecam-capture-correct",
    ),
    path(
        "captures/<int:pk>/reread/",
        views.capture_reread,
        name="platecam-capture-reread",
    ),
    path(
        "captures/<int:pk>/vehicle/",
        views.capture_add_vehicle,
        name="platecam-capture-vehicle",
    ),
    path("accuracy/", views.accuracy, name="platecam-accuracy"),
    path("accuracy/sample/", views.accuracy_sample, name="platecam-accuracy-sample"),
    path(
        "accuracy/sample/<int:pk>/", views.accuracy_mark, name="platecam-accuracy-mark"
    ),
    path("cameras/", views.cameras, name="platecam-cameras"),
    path("cameras/add/", views.camera_add, name="platecam-camera-add"),
    path("cameras/ocr/", views.ocr_settings, name="platecam-ocr-settings"),
    path("cameras/<int:pk>/", views.camera_detail, name="platecam-camera"),
    path("cameras/<int:pk>/edit/", views.camera_edit, name="platecam-camera-edit"),
    path(
        "cameras/<int:pk>/toggle/", views.camera_toggle, name="platecam-camera-toggle"
    ),
    path(
        "cameras/<int:pk>/delete/", views.camera_delete, name="platecam-camera-delete"
    ),
    path("cameras/<int:pk>/test/", views.camera_test, name="platecam-camera-test"),
    path(
        "cameras/<int:pk>/pairings/add/",
        views.pairing_add,
        name="platecam-pairing-add",
    ),
    path(
        "pairings/<int:pk>/toggle/",
        views.pairing_toggle,
        name="platecam-pairing-toggle",
    ),
    path(
        "pairings/<int:pk>/delete/",
        views.pairing_delete,
        name="platecam-pairing-delete",
    ),
    path("vehicles/", views.vehicles, name="platecam-vehicles"),
    path("vehicles/add/", views.vehicle_add, name="platecam-vehicle-add"),
    path("vehicles/<int:pk>/edit/", views.vehicle_edit, name="platecam-vehicle-edit"),
    path(
        "vehicles/<int:pk>/toggle/",
        views.vehicle_toggle,
        name="platecam-vehicle-toggle",
    ),
    path(
        "vehicles/<int:pk>/delete/",
        views.vehicle_delete,
        name="platecam-vehicle-delete",
    ),
]
