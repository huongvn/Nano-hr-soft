"""
Django application configuration for the biometric app.
"""

from django.apps import AppConfig
from django.conf import settings


class BiometricConfig(AppConfig):
    """
    This class defines the configuration for the biometric Django app. It sets the
    default auto field to use a BigAutoField for model primary keys.

    Attributes:
        default_auto_field (str): The default auto field to use for model primary keys.
        name (str): The name of the Django app, which is 'biometric'.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "biometric"

    def ready(self):
        from django.urls import include, path

        from horilla.urls import urlpatterns

        settings.APPS.append("biometric")
        urlpatterns.append(
            path("biometric/", include("biometric.urls")),
        )

        from biometric import sidebar  # noqa: F401
        from biometric import media_rules, signals  # noqa: F401

        media_rules.register()
        self._register_audit()

        from django.apps import apps

        if apps.is_installed("attendance"):
            from biometric import attendance_ext  # noqa: F401

        super().ready()

    @staticmethod
    def _register_audit():
        """
        Access-control records keep a change history (specs/004-access-control
        FR-018). Registered here, outside horilla_audit's managed set, so the
        audit settings page never drops them.
        """
        from auditlog.registry import auditlog

        from biometric.models import (
            AccessAssignment,
            AccessControlSetting,
            AccessLevel,
            AccessSchedule,
            AccessValidityOverride,
            CgwGateway,
            GwAlert,
            LiftBoard,
            LiftFloor,
        )

        targets = {
            AccessSchedule: {},
            AccessLevel: {"m2m_fields": {"devices", "floors"}},
            AccessAssignment: {},
            AccessValidityOverride: {},
            AccessControlSetting: {},
            # specs/005-cgw-lift-gateway
            # Liveness churn and the token hash are not audit history.
            CgwGateway: {
                "exclude_fields": [
                    "last_seen",
                    "last_ip",
                    "connected",
                    "token_hash",
                    "status",
                    "status_at",
                    "firmware",
                ]
            },
            LiftBoard: {"exclude_fields": ["last_seen", "online", "firmware"]},
            LiftFloor: {},
            GwAlert: {},
        }
        for model, extra in targets.items():
            if not auditlog.contains(model):
                auditlog.register(model, serialize_data=True, **extra)
