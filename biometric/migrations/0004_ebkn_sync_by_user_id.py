"""
Key the EBKN sync queue by terminal user ID instead of employee.

The queue row must outlive the mapping and the employee: it is what says
which terminal user to delete. The table is new in 0003 and still empty on
any install, so the added column needs no real default.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("biometric", "0003_ebkn_terminals"),
        ("employee", "0009_alter_actiontype_is_active_and_more"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="ebknusersync",
            name="biometric_ebknusersync_unique_pair",
        ),
        migrations.AddField(
            model_name="ebknusersync",
            name="user_id",
            field=models.CharField(default="", max_length=100),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="ebknusersync",
            name="employee",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="ebkn_syncs",
                to="employee.employee",
            ),
        ),
        migrations.AddConstraint(
            model_name="ebknusersync",
            constraint=models.UniqueConstraint(
                fields=("terminal", "user_id"),
                name="biometric_ebknusersync_unique_user",
            ),
        ),
    ]
