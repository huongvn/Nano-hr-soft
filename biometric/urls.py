"""
Module: urls

Description:
This module defines URL patterns for routing HTTP requests to views
in the biometric management application.
It imports the `path` function from `django.urls` for defining URL
patterns and imports views for handling requests.
Additionally, it imports the `BiometricDevices` model for use in URL patterns
that require device IDs.

"""

from django.urls import path

from biometric.cbv import biometric

from . import access_views, cgw_views, ebkn_views, views
from .models import BiometricDevices

urlpatterns = [
    path(
        "biometric-device-add/",
        biometric.BiometricFormView.as_view(),
        name="biometric-device-add",
    ),
    path(
        "biometric-device-edit/<uuid:pk>/",
        biometric.BiometricFormView.as_view(),
        name="biometric-device-edit",
    ),
    path(
        "biometric-card-view/",
        biometric.BiometricCardView.as_view(),
        name="biometric-card-view",
    ),
    path(
        "biometric-navbar/",
        biometric.BiometricNavBar.as_view(),
        name="biometric-navbar",
    ),
    path(
        "biometric-device-schedule/<uuid:pk>/",
        biometric.BiometricSheduleForm.as_view(),
        name="biometric-device-schedule",
    ),
    path(
        "view-biometric-devices/",
        views.biometric_devices_view,
        name="view-biometric-devices",
    ),
    path(
        "biometric-device-live-capture/",
        views.biometric_device_live,
        name="biometric-device-live-capture",
    ),
    # path(
    #     "biometric-device-schedule/<uuid:device_id>/",
    #     views.biometric_device_schedule,
    #     name="biometric-device-schedule",
    # ),
    path(
        "biometric-device-unschedule/<uuid:device_id>/",
        views.biometric_device_unschedule,
        name="biometric-device-unschedule",
    ),
    path(
        "biometric-device-test/<uuid:device_id>/",
        views.biometric_device_test,
        name="biometric-device-test",
    ),
    path(
        "biometric-device-fetch-logs/<uuid:device_id>/",
        views.biometric_device_fetch_logs,
        name="biometric-device-fetch-logs",
    ),
    path(
        "biometric-device-bulk-fetch-logs/",
        views.biometric_device_bulk_fetch_logs,
        name="biometric-device-bulk-fetch-logs",
    ),
    # path(
    #     "biometric-device-add",
    #     views.biometric_device_add,
    #     name="biometric-device-add",
    # ),
    # path(
    #     "biometric-device-edit/<uuid:device_id>/",
    #     views.biometric_device_edit,
    #     name="biometric-device-edit",
    # ),
    path(
        "biometric-device-delete/<uuid:device_id>/",
        views.biometric_device_delete,
        name="biometric-device-delete",
    ),
    path(
        "biometric-device-archive/<uuid:device_id>/",
        views.biometric_device_archive,
        name="biometric-device-archive",
    ),
    path(
        "biometric-device-employees/<uuid:device_id>/",
        views.biometric_device_employees,
        name="biometric-device-employees",
        kwargs={"model": BiometricDevices},
    ),
    path(
        "search-employee-in-device/",
        views.search_employee_device,
        name="search-employee-in-device",
    ),
    path(
        "find-employee-badge-id/",
        views.find_employee_badge_id,
        name="find-employee-badge-id",
    ),
    path(
        "add-biometric-user/<uuid:device_id>/",
        views.add_biometric_user,
        name="add-biometric-user",
    ),
    path(
        "map-biometric-users/<uuid:device_id>/",
        views.map_biometric_users,
        name="map-biometric-users",
    ),
    path(
        "add-dahua-biometric-user/<uuid:device_id>/",
        views.add_dahua_biometric_user,
        name="add-dahua-biometric-user",
    ),
    path(
        "delete-dahua-user/<uuid:obj_id>/",
        views.delete_dahua_user,
        name="delete-dahua-user",
    ),
    path(
        "delete-dahua-user/",
        views.delete_dahua_user,
        name="delete-dahua-user",
    ),
    path(
        "delete-etimeoffice-user/",
        views.delete_etimeoffice_user,
        name="delete-etimeoffice-user",
    ),
    path(
        "delete-etimeoffice-user/<uuid:obj_id>/",
        views.delete_etimeoffice_user,
        name="delete-etimeoffice-user",
    ),
    path(
        "enable-cosec-face-recognition/<str:user_id>/<uuid:device_id>/",
        views.enable_cosec_face_recognition,
        name="enable-cosec-face-recognition",
    ),
    path(
        "edit-cosec-user/<str:user_id>/<uuid:device_id>/",
        views.edit_cosec_user,
        name="edit-cosec-user",
    ),
    path(
        "delete-biometric-user/<int:uid>/<uuid:device_id>/",
        views.delete_biometric_user,
        name="delete-biometric-user",
    ),
    path(
        "delete-cosec-user/<str:user_id>/<uuid:device_id>/",
        views.delete_horilla_cosec_user,
        name="delete-cosec-user",
    ),
    path(
        "biometric-users-bulk-delete/",
        views.bio_users_bulk_delete,
        name="biometric-users-bulk-delete",
    ),
    path(
        "cosec-users-bulk-delete/",
        views.cosec_users_bulk_delete,
        name="cosec-users-bulk-delete",
    ),
    # EBKN FaceID terminals (specs/002-ebkn-faceid/contracts/ui.md)
    path(
        "ebkn/<uuid:device_id>/state/<str:action>/",
        ebkn_views.ebkn_set_state,
        name="ebkn-set-state",
    ),
    path(
        "ebkn/<uuid:device_id>/sync-time/",
        ebkn_views.ebkn_sync_time,
        name="ebkn-sync-time",
    ),
    path(
        "ebkn/<uuid:device_id>/fetch-logs/",
        ebkn_views.ebkn_fetch_logs,
        name="ebkn-fetch-logs",
    ),
    path(
        "ebkn/command/<int:pk>/",
        ebkn_views.ebkn_command_status,
        name="ebkn-command-status",
    ),
    path(
        "ebkn/unknown-terminals/",
        ebkn_views.ebkn_unknown_terminals,
        name="ebkn-unknown-terminals",
    ),
    path(
        "ebkn/unknown-terminals/<int:pk>/dismiss/",
        ebkn_views.ebkn_unknown_dismiss,
        name="ebkn-unknown-dismiss",
    ),
    path(
        "ebkn/unmatched-logs/",
        ebkn_views.ebkn_unmatched_logs,
        name="ebkn-unmatched-logs",
    ),
    path(
        "ebkn/map-user/",
        ebkn_views.ebkn_map_user,
        name="ebkn-map-user",
    ),
    path(
        "ebkn/face-photo/<int:employee_id>/",
        ebkn_views.ebkn_face_photo,
        name="ebkn-face-photo",
    ),
    path(
        "ebkn/<uuid:device_id>/employees/",
        ebkn_views.ebkn_terminal_employees,
        name="ebkn-terminal-employees",
    ),
    path(
        "ebkn/<uuid:device_id>/assign/",
        ebkn_views.ebkn_assign,
        name="ebkn-assign",
    ),
    path(
        "ebkn/<uuid:device_id>/resend/<uuid:mapping_id>/",
        ebkn_views.ebkn_resend,
        name="ebkn-resend",
    ),
    path(
        "ebkn/<uuid:device_id>/unassign/<uuid:mapping_id>/",
        ebkn_views.ebkn_unassign,
        name="ebkn-unassign",
    ),
    path(
        "ebkn/<uuid:device_id>/import-users/",
        ebkn_views.ebkn_import_users,
        name="ebkn-import-users",
    ),
    path(
        "ebkn/import/<int:pk>/",
        ebkn_views.ebkn_import_review,
        name="ebkn-import-review",
    ),
    path(
        "ebkn/<uuid:device_id>/time-zone/",
        ebkn_views.ebkn_time_zone,
        name="ebkn-time-zone",
    ),
    path(
        "ebkn/<uuid:device_id>/recalculate/",
        ebkn_views.ebkn_recalculate,
        name="ebkn-recalculate",
    ),
    # Access control (specs/004-access-control/contracts/ui.md)
    # Canopi Gateways (specs/005-cgw-lift-gateway/contracts/ui.md)
    path("cgw/", cgw_views.cgw_gateways, name="cgw-gateways"),
    path("cgw/add/", cgw_views.cgw_gateway_add, name="cgw-gateway-add"),
    path("cgw/<int:pk>/", cgw_views.cgw_gateway, name="cgw-gateway"),
    path(
        "cgw/<int:pk>/state/<str:action>/",
        cgw_views.cgw_gateway_state,
        name="cgw-gateway-state",
    ),
    # Gateway monitoring and control (US5)
    path(
        "cgw/<int:pk>/status/",
        cgw_views.cgw_gateway_status,
        name="cgw-gateway-status",
    ),
    path(
        "cgw/<int:pk>/settings/",
        cgw_views.cgw_gateway_settings,
        name="cgw-gateway-settings",
    ),
    path(
        "cgw/<int:pk>/reboot/",
        cgw_views.cgw_gateway_reboot,
        name="cgw-gateway-reboot",
    ),
    path(
        "cgw/<int:pk>/alerts/",
        cgw_views.cgw_gateway_alerts,
        name="cgw-gateway-alerts",
    ),
    path(
        "cgw/<int:pk>/alert/<int:alert_pk>/ack/",
        cgw_views.cgw_gateway_alert_ack,
        name="cgw-gateway-alert-ack",
    ),
    path("cgw/board/<int:pk>/", cgw_views.cgw_board, name="cgw-board"),
    path(
        "cgw/board/<int:pk>/history/",
        cgw_views.cgw_board_history,
        name="cgw-board-history",
    ),
    path(
        "cgw/board/<int:pk>/floors/",
        cgw_views.cgw_board_floors,
        name="cgw-board-floors",
    ),
    path(
        "cgw/board/<int:pk>/refresh/",
        cgw_views.cgw_board_refresh,
        name="cgw-board-refresh",
    ),
    path(
        "cgw/board/<int:pk>/entries/",
        cgw_views.cgw_board_entries,
        name="cgw-board-entries",
    ),
    path(
        "cgw/board/<int:pk>/resend/",
        cgw_views.cgw_board_resend,
        name="cgw-board-resend",
    ),
    path(
        "cgw/<int:pk>/device/<str:kind>/<int:child_pk>/<str:action>/",
        cgw_views.cgw_child_state,
        name="cgw-child-state",
    ),
    path("access/", access_views.access_control, name="access-control"),
    path(
        "access/schedules/",
        access_views.access_control,
        {"tab": "schedules"},
        name="access-schedules",
    ),
    path(
        "access/levels/",
        access_views.access_control,
        {"tab": "levels"},
        name="access-levels",
    ),
    path(
        "access/validity/",
        access_views.access_control,
        {"tab": "validity"},
        name="access-validity",
    ),
    path(
        "access/schedule/new/",
        access_views.access_schedule_form,
        name="access-schedule-create",
    ),
    path(
        "access/schedule/<int:pk>/",
        access_views.access_schedule_form,
        name="access-schedule-edit",
    ),
    path(
        "access/schedule/<int:pk>/delete/",
        access_views.access_schedule_delete,
        name="access-schedule-delete",
    ),
    path(
        "access/level/new/", access_views.access_level_form, name="access-level-create"
    ),
    path(
        "access/level/<int:pk>/",
        access_views.access_level_form,
        name="access-level-edit",
    ),
    path(
        "access/level/<int:pk>/delete/",
        access_views.access_level_delete,
        name="access-level-delete",
    ),
    path(
        "access/validity/switch/",
        access_views.access_validity_switch,
        name="access-validity-switch",
    ),
    path(
        "access/validity/<int:company_id>/review/",
        access_views.access_validity_review,
        name="access-validity-review",
    ),
    path(
        "access/override/<int:employee_id>/",
        access_views.access_override,
        name="access-override",
    ),
    path(
        "access/employee/",
        access_views.access_employee_search,
        name="access-employee-search",
    ),
    path(
        "access/employee/<int:employee_id>/",
        access_views.access_employee,
        name="access-employee",
    ),
]
