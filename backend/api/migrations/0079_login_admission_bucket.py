from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("api", "0078_apply_client_requirement_list")]

    operations = [
        migrations.CreateModel(
            name="LoginAdmissionBucket",
            fields=[
                ("key", models.CharField(max_length=66, primary_key=True, serialize=False)),
                ("entries", models.JSONField(default=list)),
                ("expires_at", models.DateTimeField()),
            ],
            options={
                "db_table": "api_login_admission_bucket",
                "indexes": [models.Index(fields=["expires_at"], name="login_admit_exp_idx")],
            },
        ),
    ]
