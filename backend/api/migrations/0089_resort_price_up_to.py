import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: the top of a destination's price range ("Up to", pesos), beside starting_price (0088).

    A single nullable numeric(10,2) column on api_resort. No default, no backfill: every existing destination keeps NULL. The previous
    backend never names the column, so it keeps working while the deploy replaces it. Reversible (drops the column).
    """

    dependencies = [
        ("api", "0088_resort_starting_price"),
    ]

    operations = [
        migrations.AddField(
            model_name="resort",
            name="price_up_to",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                max_digits=10,
                null=True,
                validators=[django.core.validators.MinValueValidator(0)],
            ),
        ),
    ]
