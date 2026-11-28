from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: one column with a blank database default (db_default, so an older
    backend still serving during the deploy can keep inserting profiles). No data backfill; every existing
    account stays unclassified and keeps its current access until an admin
    classifies it. Reversible (drops the column)."""

    dependencies = [("api", "0085_sanitaryinspection_draft_provenance")]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="sanitation_account_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "Unclassified"),
                    ("office", "Sanitation Office"),
                    ("barangay_sanidad", "Barangay Sanidad"),
                    ("establishment_inspector", "Establishment Inspector"),
                    ("household_surveyor", "Household Surveyor"),
                ],
                db_default="",
                default="",
                max_length=32,
            ),
        ),
    ]
