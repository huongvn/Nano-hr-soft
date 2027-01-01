"""
The Vehicles menu (specs/006-plate-cameras): the module's own top-level menu.
Loaded through the "platecam" entry of settings.SIDEBARS; only when installed.
"""

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

MENU = _("Vehicles")
IMG_SRC = "biometric/images/devices.svg"
ACCESSIBILITY = "platecam.sidebar.menu_accessibility"
VIEW = "attendance.view_attendance"
MANAGE = "biometric.manage_access_control"

SUBMENUS = [
    {
        "menu": _("Captures"),
        "redirect": reverse_lazy("platecam-captures"),
        "match_prefixes": ["/platecam/captures/"],
        "accessibility": "platecam.sidebar.menu_accessibility",
    },
    {
        "menu": _("Accuracy"),
        "redirect": reverse_lazy("platecam-accuracy"),
        "match_prefixes": ["/platecam/accuracy/"],
        "accessibility": "platecam.sidebar.menu_accessibility",
    },
    {
        "menu": _("Cameras"),
        "redirect": reverse_lazy("platecam-cameras"),
        "match_prefixes": ["/platecam/cameras/"],
        "accessibility": "platecam.sidebar.menu_accessibility",
    },
    {
        "menu": _("Vehicle registry"),
        "redirect": reverse_lazy("platecam-vehicles"),
        "match_prefixes": ["/platecam/vehicles/"],
        "accessibility": "platecam.sidebar.menu_accessibility",
    },
]


def menu_accessibility(request, submenu, user_perms, *args, **kwargs):
    user = request.user
    return user.is_superuser or user.has_perm(VIEW) or user.has_perm(MANAGE)
