from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Additive: archive instead of delete for Sanitation establishments.

    Four columns and one index on api_sanitaryestablishment. is_archived has a real
    database default (false; archive_reason too: empty text) so the previous backend can keep inserting rows while the
    deploy replaces it. No data backfill: every existing establishment stays active.
    Reversible (drops the columns and the index).
    """

    dependencies = [
        ("api", "0086_userprofile_sanitation_account_type"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="sanitaryestablishment",
            name="is_archived",
            field=models.BooleanField(db_default=False, default=False, editable=False),
        ),
        migrations.AddField(
            model_name="sanitaryestablishment",
            name="archived_at",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="sanitaryestablishment",
            name="archived_by",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="sanitaryestablishment",
            name="archive_reason",
            field=models.TextField(blank=True, db_default="", default="", editable=False),
        ),
        migrations.AddIndex(
            model_name="sanitaryestablishment",
            index=models.Index(fields=["is_archived"], name="san_est_archived_idx"),
        ),
    ]
