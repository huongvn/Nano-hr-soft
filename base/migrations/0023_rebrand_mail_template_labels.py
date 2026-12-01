"""
Rebrand user-visible labels (spec 001-ui-style, FR-001).

* HorillaMailTemplate gets the verbose name "Mail Template". Django had derived
  "horilla mail template" from the class name, and the permission screens showed it.
* Stored permission names for that model ("Can add horilla mail template", ...) are
  renamed to match. Django only writes permission names when it creates them, so
  existing databases need this step.
* The auto check-out help text says Canopi.
"""

from django.db import migrations, models

OLD = "horilla mail template"
NEW = "mail template"


def _rename(apps, old, new):
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    ct = ContentType.objects.filter(
        app_label="base", model="horillamailtemplate"
    ).first()
    if ct is None:
        return
    for perm in Permission.objects.filter(content_type=ct, name__contains=old):
        perm.name = perm.name.replace(old, new)
        perm.save(update_fields=["name"])


def forward(apps, schema_editor):
    _rename(apps, OLD, NEW)


def backward(apps, schema_editor):
    _rename(apps, NEW, OLD)


class Migration(migrations.Migration):

    dependencies = [
        ("base", "0022_jobposition_headcount"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="horillamailtemplate",
            options={
                "verbose_name": "Mail Template",
                "verbose_name_plural": "Mail Templates",
            },
        ),
        migrations.AlterField(
            model_name="employeeshiftschedule",
            name="auto_punch_out_time",
            field=models.TimeField(
                blank=True,
                help_text="Time at which Canopi will automatically check out the employee attendance if they forget.",
                null=True,
                verbose_name="Automatic Check Out Time",
            ),
        ),
        migrations.RunPython(forward, backward),
    ]
