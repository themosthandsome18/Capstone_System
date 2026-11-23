"""Extend frozen 0084 without reconstructing historical provenance."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("api", "0084_sanitaryinspection_base_inspection")]
    operations = [
        migrations.AddField(
            model_name="sanitaryinspection", name="base_inspection_known_empty",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.AddField(
            model_name="sanitaryinspection", name="expected_requirement_catalogue",
            field=models.JSONField(null=True, blank=True, editable=False),
        ),
    ]
