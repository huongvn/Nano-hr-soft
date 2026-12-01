"""
Make "Canopi" the default colour theme (spec 001-ui-style, data-model.md).

Adds the Canopi theme row, moves the default flag to it and renames the former default
"Coral Red Theme (Default)" to "Coral Red Theme", which stays selectable. CompanyTheme
rows are not touched, so a company that picked a theme keeps it.

The colour values are copied here as a literal, so later palette edits in
horilla_theme/brand.py do not rewrite history.
"""

from django.db import migrations

CORAL_OLD = "Coral Red Theme (Default)"
CORAL_NEW = "Coral Red Theme"
CANOPI = "Canopi"
CANOPI_DESCRIPTION = "Canopi brand palette (navy, blue, mint)"
CANOPI_COLOURS = {
    "primary_50": "#f5f6ff",
    "primary_100": "#eaeeff",
    "primary_200": "#d4dcff",
    "primary_300": "#b1bfff",
    "primary_400": "#8299ff",
    "primary_500": "#5271ff",
    "primary_600": "#4661dd",
    "primary_700": "#3a51bb",
    "primary_800": "#2e4199",
    "primary_900": "#202f73",
    "dark_50": "#e4e6ec",
    "dark_100": "#8a91ab",
    "dark_200": "#5b6483",
    "dark_300": "#383e51",
    "dark_400": "#4b526c",
    "dark_500": "#1a2036",
    "dark_600": "#01071d",
    "secondary_50": "#f7f8fa",
    "secondary_100": "#f1f2f6",
    "secondary_200": "#e4e6ec",
    "secondary_300": "#cfd2de",
    "secondary_400": "#b1bfff",
    "secondary_500": "#8299ff",
    "secondary_600": "#4661dd",
    "secondary_700": "#383e51",
    "secondary_800": "#262936",
    "secondary_900": "#1a2036",
}


def forward(apps, schema_editor):
    Theme = apps.get_model("horilla_theme", "HorillaColorTheme")
    if not Theme.objects.exists():
        # Fresh install: the post_migrate seeder (horilla_theme/signals.py) creates
        # every theme from THEMES_DATA, Canopi first and default, but only when the
        # table is empty. Creating a row here would stop it seeding the rest.
        return
    canopi, _created = Theme.objects.get_or_create(
        name=CANOPI,
        defaults={"description": CANOPI_DESCRIPTION, **CANOPI_COLOURS},
    )
    Theme.objects.exclude(pk=canopi.pk).filter(is_default=True).update(is_default=False)
    if not canopi.is_default:
        canopi.is_default = True
        canopi.save(update_fields=["is_default"])
    if not Theme.objects.filter(name=CORAL_NEW).exists():
        Theme.objects.filter(name=CORAL_OLD).update(name=CORAL_NEW)


def backward(apps, schema_editor):
    Theme = apps.get_model("horilla_theme", "HorillaColorTheme")
    CompanyTheme = apps.get_model("horilla_theme", "CompanyTheme")
    if not Theme.objects.filter(name=CORAL_OLD).exists():
        Theme.objects.filter(name=CORAL_NEW).update(name=CORAL_OLD)
    coral = Theme.objects.filter(name=CORAL_OLD).first()
    canopi = Theme.objects.filter(name=CANOPI).first()
    if coral is not None:
        Theme.objects.filter(is_default=True).exclude(pk=coral.pk).update(
            is_default=False
        )
        if not coral.is_default:
            coral.is_default = True
            coral.save(update_fields=["is_default"])
    if canopi is not None:
        if CompanyTheme.objects.filter(theme=canopi).exists():
            if canopi.is_default and coral is not None:
                canopi.is_default = False
                canopi.save(update_fields=["is_default"])
        else:
            canopi.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("horilla_theme", "0002_alter_companytheme_is_active_and_more"),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
