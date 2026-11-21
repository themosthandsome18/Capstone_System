"""Add the owner-approved Pool / Resort catalogue without rewriting history.

The owner approved equivalence with Resort / Picnic Ground. Independent
Sanitation client confirmation of this classification mapping is still pending.
"""
from collections import Counter

from django.db import migrations, transaction


CANONICAL = "Resort / Picnic Ground"
TARGET = "Pool / Resort"
SIZES = ("sp", "large")
# Frozen approved catalogue, not imports from runtime seeders or model code.
REQUIREMENTS = (
    "Xerox copy of DTI/SEC/CDA",
    "Barangay Clearance of owner",
    "Chest X-ray Results (Owner & employees)",
    "CTC/Cedula of owner and employees",
    "1x1 picture of owner and employees",
    "Potability of Water Supply - Physical/Chemical Examination",
    "Potability of Water Supply - Microbiological Examination",
    "Trained Lifeguard",
    "Life Saving Equipment",
    "First Aid Kit",
    "Waste Water Treatment Facility",
)


def add_pool_resort_requirements(apps, schema_editor):
    BusinessType = apps.get_model("api", "SanitaryBusinessType")
    Requirement = apps.get_model("api", "SanitaryRequirement")
    alias = schema_editor.connection.alias
    expected = Counter((size, name, True) for size in SIZES for name in REQUIREMENTS)
    with transaction.atomic(using=alias):
        types = {
            row.name: row for row in BusinessType.objects.using(alias).select_for_update()
            .filter(name__in=(CANONICAL, TARGET)).order_by("name")
        }
        canonical = types.get(CANONICAL)
        if canonical is not None:
            source = Counter(Requirement.objects.using(alias).select_for_update()
                             .filter(business_type=canonical)
                             .values_list("permit_size", "requirement_name", "is_required"))
            # A wholly empty/absent source is normal in an unseeded fresh DB.
            # A populated source must match in both sizes; never guess or repair.
            if source and source != expected:
                raise RuntimeError("Migration 0080 aborted: canonical resort catalogue differs from the approved list.")

        pool, _ = BusinessType.objects.using(alias).get_or_create(
            name=TARGET, defaults={"inspection_frequency": "monthly"},
        )
        pool = BusinessType.objects.using(alias).select_for_update().get(pk=pool.pk)
        present = Counter(Requirement.objects.using(alias).select_for_update()
                          .filter(business_type=pool)
                          .values_list("permit_size", "requirement_name", "is_required"))
        if present - expected:
            raise RuntimeError("Migration 0080 aborted: existing Pool / Resort catalogue needs owner review; nothing was replaced.")
        for size in SIZES:
            for name in REQUIREMENTS:
                Requirement.objects.using(alias).get_or_create(
                    business_type=pool, permit_size=size, requirement_name=name,
                    defaults={"is_required": True},
                )


class Migration(migrations.Migration):
    atomic = True
    dependencies = [("api", "0079_login_admission_bucket")]
    operations = [
        # Keep the rows on rollback: existing visits/renewals may refer to names.
        migrations.RunPython(add_pool_resort_requirements, migrations.RunPython.noop),
    ]
