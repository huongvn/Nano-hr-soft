"""
Biometric App sidebar configuration
"""

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from base.context_processors import biometric_app_exists
from biometric.context_processors import biometric_is_installed

# Access Control has its own top-level menu, after Attendance and Devices
# (specs/004-access-control T047; "biometric" follows "attendance" in
# settings.SIDEBARS). Biometric Devices and Gateways are in the Devices menu
# (devices_sidebar.py, specs/005-cgw-lift-gateway).
MENU = _("Access Control")
IMG_SRC = "biometric/images/access-control.svg"
ACCESSIBILITY = "biometric.sidebar.access_control_accessibility"

SUBMENUS = [
    {
        "menu": _("Schedules"),
        "redirect": reverse_lazy("access-schedules"),
        "match_prefixes": ["/biometric/access/schedule/"],
    },
    {
        "menu": _("Access levels"),
        "redirect": reverse_lazy("access-levels"),
        "match_prefixes": [
            "/biometric/access/level/",
            "/biometric/access/employee/",
        ],
    },
    {
        "menu": _("Validity dates"),
        "redirect": reverse_lazy("access-validity"),
        "match_prefixes": ["/biometric/access/override/"],
    },
]


def biometric_device_accessibility(request, submenu, user_perms, *args, **kwargs):
    """
    Determine if the biometric device submenu should be accessible to the user.

    This function checks if the biometric app exists, if the user has the
    necessary permissions to view biometric devices, and if the biometric
    system is installed.

    Args:
        request: The HTTP request object.
        submenu: The submenu being accessed.
        user_perms: The permissions of the user.
        *args: Additional arguments.
        **kwargs: Additional keyword arguments.

    Returns:
        bool: True if the submenu should be accessible, False otherwise.
    """
    return (
        biometric_app_exists(None).get("biometric_app_exists")
        and request.user.has_perm("biometric.view_biometricdevices")
        and biometric_is_installed(request)["is_installed"]
    )


def access_control_accessibility(request, submenu, user_perms, *args, **kwargs):
    """Shown to whoever may manage access control or view biometric devices."""
    return (
        biometric_app_exists(None).get("biometric_app_exists")
        and (
            request.user.has_perm("biometric.manage_access_control")
            or request.user.has_perm("biometric.view_biometricdevices")
        )
        and biometric_is_installed(request)["is_installed"]
    )
