import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: one optional "starting price" (pesos) on a destination.

    A single nullable numeric(10,2) column on api_resort. No default, no backfill: every existing destination keeps NULL ("not set").
    The previous backend never names the column, so it keeps working while the deploy replaces it. Reversible (drops the column).
    """

    dependencies = [
        ("api", "0087_sanitaryestablishment_archive"),
    ]

    operations = [
        migrations.AddField(
            model_name="resort",
            name="starting_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                max_digits=10,
                null=True,
                validators=[django.core.validators.MinValueValidator(0)],
            ),
        ),
    ]
