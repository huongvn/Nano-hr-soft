"""Django application configuration for the optional plate-camera app."""

from django.apps import AppConfig
from django.conf import settings
from django.utils.translation import gettext_lazy as _


class PlatecamConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "platecam"
    verbose_name = _("Plate cameras")

    def ready(self):
        from django.urls import include, path

        from horilla.urls import urlpatterns

        settings.APPS.append("platecam")
        urlpatterns.append(path("platecam/", include("platecam.urls")))

        from platecam import media_rules, signals  # noqa: F401

        media_rules.register()
        self._register_audit()
        super().ready()

    @staticmethod
    def _register_audit():
        from auditlog.registry import auditlog

        from platecam.models import (
            CameraPairing,
            PlateCamera,
            PlateOcrSettings,
            PlateVehicle,
        )

        targets = {
            PlateCamera: {
                "exclude_fields": [
                    "password",
                    "last_test_at",
                    "last_test_ok",
                    "last_test_message",
                ],
                # The history keeps the address, never a secret inside it.
                "mask_fields": ["address"],
                "mask_callable": "platecam.addresses.mask_address",
            },
            CameraPairing: {},
            PlateVehicle: {},
            PlateOcrSettings: {},
        }
        for model, extra in targets.items():
            if not auditlog.contains(model):
                auditlog.register(model, serialize_data=True, **extra)
