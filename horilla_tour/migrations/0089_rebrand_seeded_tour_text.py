"""
Rebrand the seeded guided-tour text from Horilla to Canopi (spec 001-ui-style, FR-001).

Only the exact texts written by the seed migrations (0002, 0004, 0006, 0007) are
rewritten, so tours an admin has edited are left as they are. The reverse restores
the same exact texts.
"""

from django.db import migrations

STEP_TITLES = {
    "Welcome to Horilla 👋": "Welcome to Canopi 👋",
}
STEP_DESCRIPTIONS = {
    "This is your home base. KPIs, charts and quick actions update automatically as "
    "your team uses Horilla.": "This is your home base. KPIs, charts and quick actions "
    "update automatically as your team uses Canopi.",
    "This is the Company page. Everything in Horilla — employees, leave, payroll — is "
    "scoped to a company, so you must create one first.": "This is the Company page. "
    "Everything in Canopi — employees, leave, payroll — is scoped to a company, so you "
    "must create one first.",
    "Generate payslips for a pay period in one click — Horilla calculates gross pay, "
    "deductions and net pay automatically.": "Generate payslips for a pay period in one "
    "click — Canopi calculates gross pay, deductions and net pay automatically.",
}
TOUR_DESCRIPTIONS = {
    "How to add and configure your company profile in Horilla.": "How to add and "
    "configure your company profile in Canopi.",
    "A quick look at your Horilla home dashboard.": "A quick look at your Canopi home "
    "dashboard.",
}


def _apply(apps, mapping_steps_title, mapping_steps_desc, mapping_tours_desc):
    TourStep = apps.get_model("horilla_tour", "TourStep")
    Tour = apps.get_model("horilla_tour", "Tour")
    for old, new in mapping_steps_title.items():
        TourStep.objects.filter(title=old).update(title=new)
    for old, new in mapping_steps_desc.items():
        TourStep.objects.filter(description=old).update(description=new)
    for old, new in mapping_tours_desc.items():
        Tour.objects.filter(description=old).update(description=new)


def _flip(mapping):
    return {new: old for old, new in mapping.items()}


def forward(apps, schema_editor):
    _apply(apps, STEP_TITLES, STEP_DESCRIPTIONS, TOUR_DESCRIPTIONS)


def backward(apps, schema_editor):
    _apply(apps, _flip(STEP_TITLES), _flip(STEP_DESCRIPTIONS), _flip(TOUR_DESCRIPTIONS))


class Migration(migrations.Migration):

    dependencies = [
        (
            "horilla_tour",
            "0088_alter_tour_is_active_alter_tourprogress_is_active_and_more",
        ),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
