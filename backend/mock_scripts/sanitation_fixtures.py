"""Explicit historical fixture hydration, never invoked by request seeding."""


def hydrate(context):
    from mock_scripts.disposable_guard import require_owned
    require_owned(context)
    from django.db import transaction
    from api import seeders
    from api.models import SanitaryEstablishment, SanitaryInspection, SanitaryInspectionChecklistItem
    from api.seed_data import SANITARY_ESTABLISHMENTS, SANITARY_INSPECTIONS
    with transaction.atomic():
        lookup = seeders.sync_sanitary_business_types_and_requirements()
        establishments = {}
        for row in SANITARY_ESTABLISHMENTS:
            data = row.copy()
            kind = lookup[data.pop('business_type')]
            name = data.pop('business_name')
            obj, _ = SanitaryEstablishment.objects.get_or_create(business_name=name,
                defaults={**data, 'business_type':kind})
            establishments[name] = obj
        for row in SANITARY_INSPECTIONS:
            data = row.copy(); obj = establishments[data.pop('business_name')]
            items = data.pop('checklist', [])
            # Dates are not unique. Any existing match is history, never repair
            # or fill it, even if there are multiple inspections or missing items.
            if obj.inspections.filter(inspection_date=data['inspection_date']).exists():
                continue
            inspection = SanitaryInspection.objects.create(establishment=obj, **data)
            SanitaryInspectionChecklistItem.objects.bulk_create([
                SanitaryInspectionChecklistItem(inspection=inspection, **item) for item in items])
        seeders.ensure_initial_permit_renewals()
        seeders.ensure_initial_sanitary_complaints()
