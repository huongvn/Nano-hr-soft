"""
One look for actions on the Devices pages (owner request 2026-12-07): every
action is a visible button, never bare text. ``{% btn %}``, ``{% btn "danger" "md" %}``
return the classes; theme tokens only (horilla_theme/BRAND.md).
"""

from django import template

register = template.Library()

BASE = (
    "inline-flex items-center gap-1 whitespace-nowrap rounded-md border font-medium "
    "no-underline cursor-pointer transition-colors"
)
SIZES = {
    "sm": "px-2.5 py-1 text-xs",  # inside tables and cards
    "md": "px-3 py-1.5 text-sm",  # page header actions
    "icon": "px-2 py-1.5 text-sm",  # an icon alone
}
KINDS = {
    "default": "border-gray-300 bg-white text-gray-700 hover:bg-gray-50 hover:text-gray-900",
    "primary": "border-primary-600 bg-primary-600 text-white hover:bg-primary-700 hover:text-white",
    "danger": "border-red-300 bg-white text-red-700 hover:bg-red-50 hover:text-red-800",
    "success": "border-green-300 bg-white text-green-700 hover:bg-green-50 hover:text-green-800",
}


@register.simple_tag
def btn(kind="default", size="sm"):
    return f"{BASE} {SIZES.get(size, SIZES['sm'])} {KINDS.get(kind, KINDS['default'])}"
