"""
Biometric App sidebar configuration
"""

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from attendance.sidebar import SUBMENUS as ATTENDANCE_SUBMENUS
from base.context_processors import biometric_app_exists
from biometric.context_processors import biometric_is_installed

biometric_submenu = {
    "menu": _("Biometric Devices"),
    "redirect": reverse_lazy("view-biometric-devices"),
    "accessibility": "biometric.sidebar.biometric_device_accessibility",
    # The "Employee" link on a device card navigates to a standalone employees
    # page that is a sibling URL, not nested under view-biometric-devices/.
    "match_prefixes": ["/biometric/biometric-device-employees/"],
}

ATTENDANCE_SUBMENUS.insert(1, biometric_submenu)

# Access Control has its own top-level menu, right after Attendance
# (specs/004-access-control T047; "biometric" follows "attendance" in
# settings.SIDEBARS). Biometric Devices stays under Attendance, above.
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
    {
        "menu": _("Gateways"),
        "redirect": reverse_lazy("cgw-gateways"),
        "match_prefixes": ["/biometric/cgw/"],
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
