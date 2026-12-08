"""
The Devices menu (specs/005-cgw-lift-gateway, owner update 2026-12-07): every
device screen in one place, right after Attendance. Loaded through the
"biometric:devices_sidebar" entry of settings.SIDEBARS.
"""

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

MENU = _("Devices")
IMG_SRC = "biometric/images/devices.svg"
ACCESSIBILITY = "biometric.sidebar.biometric_device_accessibility"

SUBMENUS = [
    {
        "menu": _("Biometric Devices"),
        "redirect": reverse_lazy("view-biometric-devices"),
        # The "Employee" link on a device card opens a sibling URL.
        "match_prefixes": ["/biometric/biometric-device-employees/"],
    },
    {
        "menu": _("Gateways"),
        "redirect": reverse_lazy("cgw-gateways"),
        "match_prefixes": ["/biometric/cgw/"],
    },
]
