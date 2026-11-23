# SAN-28 B5: additive and reversible; no data migration.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0083_sanitaryinspection_finalized_at'),
    ]

    operations = [
        migrations.AddField(
            model_name='sanitaryinspection',
            name='base_inspection',
            field=models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='api.sanitaryinspection'),
        ),
    ]
