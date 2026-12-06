import calendar
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from ..models import (
    PERMIT_STATUS_ACTIVE,
    PERMIT_STATUS_CONDITIONAL,
    PERMIT_STATUS_NO_PERMIT,
    PERMIT_STATUS_RENEWAL_DUE,
    PERMIT_STATUS_SUSPENDED,
    COMPLAINT_PRIORITY_HIGH,
    COMPLAINT_STATUS_INVESTIGATING,
    COMPLAINT_STATUS_PENDING,
    COMPLAINT_STATUS_REJECTED,
    COMPLAINT_STATUS_RESOLVED,
    HOUSEHOLD_STATUS_GOOD,
    HOUSEHOLD_STATUS_FOR_COMPLETION,
    HOUSEHOLD_STATUS_VIOLATION,
    HOUSEHOLD_TOILET_NONE,
    HOUSEHOLD_WASTE_COLLECTED,
    HOUSEHOLD_WASTE_COMPOSTED,
    HOUSEHOLD_WASTE_BURNED,
    HOUSEHOLD_WASTE_DUMPED,
    HOUSEHOLD_WATER_LEVEL_1,
    RENEWAL_PAYMENT_PAID,
    RENEWAL_PAYMENT_PARTIAL,
    RENEWAL_PAYMENT_UNPAID,
    RENEWAL_STAGE_APPLICATION_FILED,
    RENEWAL_STAGE_APPROVED,
    RENEWAL_STAGE_INSPECTION_SCHEDULED,
    RENEWAL_STAGE_LAPSED,
    RENEWAL_STAGE_NOTICE_SENT,
    RENEWAL_STAGE_PAYMENT_PENDING,
    RENEWAL_STAGE_RELEASED,
    RENEWAL_STAGE_REQUIREMENTS_REVIEW,
    SANITARY_STATUS_NOT_YET_INSPECTED,
    SANITARY_FREQUENCY_ANNUAL,
    SANITARY_FREQUENCY_MONTHLY,
    SANITARY_FREQUENCY_QUARTERLY,
    SANITARY_STATUS_FOR_COMPLETION,
    SANITARY_STATUS_GOOD,
    SANITARY_STATUS_NO_PERMIT,
    SANITARY_STATUS_UPCOMING,
    SANITARY_STATUS_VIOLATION,
    SanitaryBusinessType,
    SanitaryComplaint,
    SanitaryEstablishment,
    SanitaryInspection,
    SanitaryPermitRenewal,
    HouseholdSanitationRecord,
)
from ..seeders import ensure_initial_sanitation_data
from .requirements import current_requirement_catalogue, match_rows_to_catalogue
from .inspection_rules import (
    current_inspection, finalized_inspections_newest_first, lock_requirement_catalogue, may_pass_on_notes,
)
from ..serializers import (
    SanitaryComplaintSerializer,
    SanitaryEstablishmentSerializer,
    SanitaryInspectionSerializer,
    SanitaryPermitRenewalSerializer,
    HouseholdSanitationRecordSerializer,
)


STATUS_LABELS = {
    SANITARY_STATUS_GOOD: "Good Standing",
    SANITARY_STATUS_UPCOMING: "Upcoming",
    SANITARY_STATUS_FOR_COMPLETION: "For Completion",
    SANITARY_STATUS_VIOLATION: "Violation",
    SANITARY_STATUS_NO_PERMIT: "No Permit",
}

# Community report categories and their urgency: the one server-side copy of
# the list the mobile app offers (sanitationReportCategoryDefinitions). The
# server derives urgency from the category; a reporter cannot choose it.
COMMUNITY_REPORT_CATEGORY_PRIORITIES = {
    "Contaminated Water Source": "high",
    "Hazardous / Medical Waste": "high",
    "Severe Sewage Overflow": "high",
    "Food Establishment Hygiene": "medium",
    "Public Market Sanitation": "medium",
    "Public Restroom Maintenance": "medium",
    "Pest & Rodents Infestation": "medium",
    "Stagnant Water / Mosquito Breeding": "medium",
    "Livestock / Poultry Odor": "medium",
    "Open Burning of Waste": "medium",
    "Improper Garbage Disposal": "medium",
    "Other Sanitation Concern": "low",
}


def community_report_category(category):
    """(canonical category, urgency) for a known category, else None."""
    wanted = " ".join(str(category or "").split()).lower()
    for name, priority in COMMUNITY_REPORT_CATEGORY_PRIORITIES.items():
        if name.lower() == wanted:
            return name, priority
    return None


RENEWAL_STAGE_ORDER = [
    RENEWAL_STAGE_NOTICE_SENT,
    RENEWAL_STAGE_APPLICATION_FILED,
    RENEWAL_STAGE_REQUIREMENTS_REVIEW,
    RENEWAL_STAGE_INSPECTION_SCHEDULED,
    RENEWAL_STAGE_APPROVED,
    RENEWAL_STAGE_RELEASED,
]

RENEWAL_STAGE_PROGRESS = {
    RENEWAL_STAGE_NOTICE_SENT: 17,
    RENEWAL_STAGE_APPLICATION_FILED: 33,
    RENEWAL_STAGE_REQUIREMENTS_REVIEW: 50,
    RENEWAL_STAGE_INSPECTION_SCHEDULED: 67,
    # Retain the legacy stage's stored meaning; it is not an active step.
    RENEWAL_STAGE_PAYMENT_PENDING: 71,
    RENEWAL_STAGE_APPROVED: 83,
    RENEWAL_STAGE_RELEASED: 100,
    RENEWAL_STAGE_LAPSED: 8,
}


def with_establishment_rollups(queryset):
    return queryset.annotate(
        open_complaints_count=Count(
            "complaints",
            filter=~Q(
                complaints__status__in=[
                    COMPLAINT_STATUS_RESOLVED,
                    COMPLAINT_STATUS_REJECTED,
                ]
            ),
            distinct=True,
        ),
    )


def build_requirement_state(establishment, include_notes=False, staff_prefill=False):
    """Today's catalogue, ticked from the current inspection. Read-only.

    Carries no notes unless asked: ``include_notes`` (the Establishment Portal, which applies
    its own cutoff) or ``staff_prefill`` (the staff requirement state, only the notes a new
    inspection would carry). Each item then also has ``note``, the exact text of the matched
    row's note, or None when the item was not observed, the note is empty or may not travel."""
    base = current_inspection(establishment)
    read_notes = include_notes or (staff_prefill and may_pass_on_notes(base))
    base_rows = []
    if base is not None:
        columns = ("requirement_name", "is_complied", "notes") if read_notes else ("requirement_name", "is_complied")
        base_rows = list(base.checklist_items.order_by("id").values_list(*columns))

    catalogue = list(current_requirement_catalogue(establishment))
    matches = match_rows_to_catalogue(
        [requirement.requirement_name for requirement in catalogue], base_rows
    ).matches
    requirements = []
    for requirement, row in zip(catalogue, matches):
        item = {
            "requirement_id": requirement.pk,
            "name": requirement.requirement_name,
            "from_base": row is not None,
            "is_complied": row[1] if row else False,
        }
        if include_notes or staff_prefill:
            item["note"] = row[2] if read_notes and row and row[2] != "" else None
        requirements.append(item)

    return {
        "establishment_id": establishment.pk,
        "base_inspection_id": base.pk if base else None,
        "base_inspection_date": base.inspection_date if base else None,
        "zero_requirements": not requirements,
        "requirements": requirements,
    }


def attach_establishment_rollups(establishments):
    rows = list(establishments)
    establishment_ids = [row.id for row in rows]

    if not establishment_ids:
        return rows

    open_complaint_counts = {
        item["establishment_id"]: item["total"]
        for item in SanitaryComplaint.objects.filter(
            establishment_id__in=establishment_ids
        )
        .exclude(status__in=[COMPLAINT_STATUS_RESOLVED, COMPLAINT_STATUS_REJECTED])
        .values("establishment_id")
        .annotate(total=Count("id"))
    }
    latest_inspections = {}

    for item in (
        finalized_inspections_newest_first(
            SanitaryInspection.objects.filter(establishment_id__in=establishment_ids)
        ).values("establishment_id", "inspection_date", "next_due_date")
    ):
        latest_inspections.setdefault(item["establishment_id"], item)

    for row in rows:
        latest_inspection = latest_inspections.get(row.id, {})
        row.open_complaints_count = open_complaint_counts.get(row.id, 0)
        row.latest_inspection_date = latest_inspection.get("inspection_date")
        row.latest_inspection_next_due_date = latest_inspection.get("next_due_date")
        row._establishment_rollups_attached = True

    return rows


def get_establishment_status_counts(establishments):
    return establishments.aggregate(
        total=Count("id"),
        not_yet_inspected=Count(
            "id",
            filter=Q(compliance_status=SANITARY_STATUS_NOT_YET_INSPECTED),
        ),
        good=Count("id", filter=Q(compliance_status=SANITARY_STATUS_GOOD)),
        upcoming=Count("id", filter=Q(compliance_status=SANITARY_STATUS_UPCOMING)),
        for_completion=Count(
            "id",
            filter=Q(compliance_status=SANITARY_STATUS_FOR_COMPLETION),
        ),
        violation=Count("id", filter=Q(compliance_status=SANITARY_STATUS_VIOLATION)),
        no_permit=Count("id", filter=Q(compliance_status=SANITARY_STATUS_NO_PERMIT)),
    )


def get_permit_status_counts(establishments):
    return establishments.aggregate(
        active=Count("id", filter=Q(permit_status=PERMIT_STATUS_ACTIVE)),
        renewal_due=Count("id", filter=Q(permit_status=PERMIT_STATUS_RENEWAL_DUE)),
        conditional=Count("id", filter=Q(permit_status=PERMIT_STATUS_CONDITIONAL)),
        suspended=Count("id", filter=Q(permit_status=PERMIT_STATUS_SUSPENDED)),
        no_permit=Count("id", filter=Q(permit_status=PERMIT_STATUS_NO_PERMIT)),
    )


def get_business_type_counts(establishments):
    return {
        item["business_type_id"]: item
        for item in establishments.values("business_type_id").annotate(
            total=Count("id"),
            with_permit=Count("id", filter=Q(has_permit=True)),
            without_permit=Count("id", filter=Q(has_permit=False)),
            sp=Count("id", filter=Q(permit_size="sp")),
            large=Count("id", filter=Q(permit_size="large")),
            not_yet_inspected=Count(
                "id",
                filter=Q(compliance_status=SANITARY_STATUS_NOT_YET_INSPECTED),
            ),
            good=Count("id", filter=Q(compliance_status=SANITARY_STATUS_GOOD)),
            for_completion=Count(
                "id",
                filter=Q(compliance_status=SANITARY_STATUS_FOR_COMPLETION),
            ),
            upcoming=Count("id", filter=Q(compliance_status=SANITARY_STATUS_UPCOMING)),
            violation=Count(
                "id",
                filter=Q(compliance_status=SANITARY_STATUS_VIOLATION),
            ),
            no_permit=Count(
                "id",
                filter=Q(compliance_status=SANITARY_STATUS_NO_PERMIT),
            ),
        )
    }


def build_dashboard_business_type_rows(establishments):
    counts_by_type = get_business_type_counts(establishments)
    rows = []

    for business_type in SanitaryBusinessType.objects.order_by("name"):
        counts = counts_by_type.get(business_type.id, {})
        rows.append(
            {
                "id": business_type.id,
                "name": business_type.name,
                "inspection_frequency": business_type.inspection_frequency,
                "total": counts.get("total", 0),
                "sp": counts.get("sp", 0),
                "large": counts.get("large", 0),
                "not_yet_inspected": counts.get("not_yet_inspected", 0),
                "good_standing": counts.get("good", 0),
                "for_completion": counts.get("for_completion", 0),
                "upcoming": counts.get("upcoming", 0),
                "violation": counts.get("violation", 0),
                "no_permit": counts.get("no_permit", 0),
            }
        )

    return rows


def build_report_business_type_rows(establishments):
    counts_by_type = get_business_type_counts(establishments)
    rows = []

    for business_type in SanitaryBusinessType.objects.order_by("name"):
        counts = counts_by_type.get(business_type.id, {})

        if not counts.get("total", 0):
            continue

        rows.append(
            {
                "id": business_type.id,
                "name": business_type.name,
                "inspection_frequency": business_type.inspection_frequency,
                "total": counts.get("total", 0),
                "withPermit": counts.get("with_permit", 0),
                "withoutPermit": counts.get("without_permit", 0),
                "sp": counts.get("sp", 0),
                "large": counts.get("large", 0),
                "goodStanding": counts.get("good", 0),
                "forCompletion": counts.get("for_completion", 0),
                "upcoming": counts.get("upcoming", 0),
                "violators": counts.get("violation", 0),
                "noPermit": counts.get("no_permit", 0),
            }
        )

    return rows


def build_sanitation_dashboard_payload():
    ensure_initial_sanitation_data()

    establishments = SanitaryEstablishment.objects.select_related("business_type").filter(is_archived=False)

    counts = get_establishment_status_counts(establishments)
    total = counts["total"]
    good = counts["good"]
    upcoming = counts["upcoming"]
    for_completion = counts["for_completion"]
    violation = counts["violation"]
    no_permit = counts["no_permit"]
    by_type = build_dashboard_business_type_rows(establishments)

    recent = with_establishment_rollups(establishments).order_by("-updated_at")[:6]
    today = timezone.localdate()
    renewal_alerts = (
        SanitaryPermitRenewal.objects.select_related(
            "establishment",
            "establishment__business_type",
        )
        .filter(
            Q(expiration_date__lte=today + timedelta(days=30))
            | Q(stage__in=[RENEWAL_STAGE_PAYMENT_PENDING, RENEWAL_STAGE_LAPSED])
        )
        .filter(establishment__is_archived=False)
        .exclude(stage=RENEWAL_STAGE_RELEASED)
        .order_by("expiration_date")[:6]
    )
    complaint_alerts = (
        SanitaryComplaint.objects.select_related(
            "establishment",
            "establishment__business_type",
        )
        .filter(status__in=[COMPLAINT_STATUS_PENDING, COMPLAINT_STATUS_INVESTIGATING])
        .order_by("-reported_date")[:6]
    )
    upcoming_inspections = (
        SanitaryInspection.objects.select_related(
            "establishment",
            "establishment__business_type",
        )
        .filter(next_due_date__gte=today, establishment__is_archived=False)
        .order_by("next_due_date")[:6]
    )

    return {
        "generatedAt": timezone.now().isoformat(),
        "summary": {
            "totalEstablishments": total,
            "goodStanding": good,
            "upcoming": upcoming,
            "forCompletion": for_completion,
            "violators": violation,
            "noPermit": no_permit,
            "complianceRate": round((good / total) * 100) if total else 0,
        },
        "distribution": {
            "goodStanding": good,
            "upcoming": upcoming,
            "forCompletion": for_completion,
            "violation": violation,
            "noPermit": no_permit,
        },
        "byType": by_type,
        "recentActivity": SanitaryEstablishmentSerializer(recent, many=True).data,
        "alerts": {
            "renewals": SanitaryPermitRenewalSerializer(renewal_alerts, many=True).data,
            "complaints": SanitaryComplaintSerializer(complaint_alerts, many=True).data,
            "upcomingInspections": SanitaryInspectionSerializer(
                upcoming_inspections,
                many=True,
            ).data,
        },
    }


def build_sanitation_submissions_payload(params=None):
    ensure_initial_sanitation_data()

    params = params or {}
    search = (params.get("search") or "").strip()
    status_filter = (params.get("status") or "").strip()

    establishments = SanitaryEstablishment.objects.select_related("business_type").filter(is_archived=False)

    if search:
        establishments = establishments.filter(
            Q(business_name__icontains=search)
            | Q(owner_name__icontains=search)
            | Q(business_type__name__icontains=search)
            | Q(barangay__icontains=search)
            | Q(permit_number__icontains=search)
        )

    if status_filter and status_filter != "all":
        establishments = establishments.filter(compliance_status=status_filter)

    rows = []
    for establishment in establishments:
        submitted_date = ""
        if establishment.permit_issued_date:
            submitted_date = establishment.permit_issued_date.isoformat()
        elif establishment.created_at:
            submitted_date = establishment.created_at.date().isoformat()

        rows.append(
            {
                "id": establishment.id,
                "business_name": establishment.business_name,
                "owner_name": establishment.owner_name,
                "business_type": establishment.business_type.name,
                "business_type_id": establishment.business_type_id,
                "permit_size": establishment.permit_size,
                "permit_size_label": establishment.get_permit_size_display(),
                "barangay": establishment.barangay,
                "address": establishment.address,
                "contact_number": establishment.contact_number,
                "has_permit": establishment.has_permit,
                "permit_number": establishment.permit_number,
                "permit_issued_date": (
                    establishment.permit_issued_date.isoformat()
                    if establishment.permit_issued_date
                    else ""
                ),
                "permit_expiry_date": (
                    establishment.permit_expiry_date.isoformat()
                    if establishment.permit_expiry_date
                    else ""
                ),
                "date_submitted": submitted_date,
                "compliance_status": establishment.compliance_status,
                "compliance_status_label": STATUS_LABELS.get(
                    establishment.compliance_status,
                    establishment.compliance_status,
                ),
                "permit_status": establishment.permit_status,
                "permit_status_label": establishment.get_permit_status_display(),
            }
        )

    all_establishments = SanitaryEstablishment.objects.filter(is_archived=False)
    counts = get_establishment_status_counts(all_establishments)

    return {
        "filters": {
            "search": search,
            "status": status_filter or "all",
        },
        "summary": {
            "all": counts["total"],
            "goodStanding": counts["good"],
            "forCompletion": counts["for_completion"],
            "upcoming": counts["upcoming"],
            "violators": counts["violation"],
            "noPermit": counts["no_permit"],
        },
        "rows": rows,
    }


def build_sanitation_reports_payload(params=None):
    if not SanitaryEstablishment.objects.exists():
        ensure_initial_sanitation_data()

    params = params or {}
    business_type_id = params.get("business_type_id")
    barangay = params.get("barangay")
    permit_status = params.get("permit_status")
    compliance_status = params.get("compliance_status")
    include_questions = str(params.get("include_questions", "true")).lower() not in {
        "0",
        "false",
        "no",
    }

    establishments = SanitaryEstablishment.objects.select_related("business_type").filter(is_archived=False)

    if business_type_id:
        establishments = establishments.filter(business_type_id=business_type_id)

    if barangay:
        establishments = establishments.filter(barangay=barangay)

    if permit_status:
        establishments = establishments.filter(permit_status=permit_status)

    if compliance_status:
        establishments = establishments.filter(compliance_status=compliance_status)

    counts = get_establishment_status_counts(establishments)
    total = counts["total"]
    good = counts["good"]
    upcoming = counts["upcoming"]
    for_completion = counts["for_completion"]
    violators = counts["violation"]
    no_permit = counts["no_permit"]
    by_type = build_report_business_type_rows(establishments)
    needs_attention = build_needs_attention_list(establishments)

    question_answers = (
        build_adviser_sanitation_questions(
            establishments,
            needs_attention,
        )
        if include_questions
        else []
    )

    return {
        "filters": {
            "business_type_id": business_type_id or "",
            "barangay": barangay or "",
            "permit_status": permit_status or "",
            "compliance_status": compliance_status or "",
        },
        "generatedAt": timezone.now().isoformat(),
        "summary": {
            "totalEstablishments": total,
            "goodStanding": good,
            "upcoming": upcoming,
            "forCompletion": for_completion,
            "violators": violators,
            "noPermit": no_permit,
            "complianceRate": round((good / total) * 100) if total else 0,
        },
        "byType": by_type,
        "complaints": build_complaint_summary(establishments),
        "requirementTracker": build_requirement_tracker(establishments),
        "inspectionSchedule": build_inspection_schedule(establishments),
        "riskHotspots": build_barangay_hotspots(establishments),
        "renewalAlerts": build_renewal_alert_summary(establishments),
        "needsAttention": needs_attention,
        "questionAnswers": question_answers,
    }


def build_sanitation_complaints_payload(params=None, request=None):
    ensure_initial_sanitation_data()

    params = params or {}
    search = (params.get("search") or "").strip()
    status_filter = (params.get("status") or "").strip()
    priority_filter = (params.get("priority") or "").strip()
    barangay_filter = (params.get("barangay") or "").strip()

    complaints = SanitaryComplaint.objects.select_related(
        "establishment",
        "establishment__business_type",
    ).all()

    if search:
        complaints = complaints.filter(
            Q(complaint_id__icontains=search)
            | Q(establishment__business_name__icontains=search)
            | Q(complainant_name__icontains=search)
            | Q(category__icontains=search)
            | Q(barangay__icontains=search)
        )

    if status_filter and status_filter != "all":
        complaints = complaints.filter(status=status_filter)

    if priority_filter and priority_filter != "all":
        complaints = complaints.filter(priority=priority_filter)

    if barangay_filter and barangay_filter != "all":
        complaints = complaints.filter(barangay=barangay_filter)

    all_complaints = SanitaryComplaint.objects.all()
    serializer_context = {"request": request} if request is not None else {}

    return {
        "filters": {
            "search": search,
            "status": status_filter or "all",
            "priority": priority_filter or "all",
            "barangay": barangay_filter or "all",
        },
        "summary": {
            "total": all_complaints.count(),
            "pending": all_complaints.filter(status=COMPLAINT_STATUS_PENDING).count(),
            "investigating": all_complaints.filter(
                status=COMPLAINT_STATUS_INVESTIGATING
            ).count(),
            "resolved": all_complaints.filter(status=COMPLAINT_STATUS_RESOLVED).count(),
            "rejected": all_complaints.filter(status=COMPLAINT_STATUS_REJECTED).count(),
            "highPriority": all_complaints.filter(
                priority=COMPLAINT_PRIORITY_HIGH
            ).count(),
        },
        "byCategory": grouped_counts(all_complaints, "category"),
        "byBarangay": grouped_counts(all_complaints, "barangay"),
        "barangays": sorted(set(SanitaryComplaint.objects.values_list("barangay", flat=True))),
        "rows": SanitaryComplaintSerializer(complaints, many=True, context=serializer_context).data,
    }


def build_sanitation_permits_payload(params=None):
    ensure_initial_sanitation_data()

    params = params or {}
    search = (params.get("search") or "").strip()
    permit_status = (params.get("permit_status") or "").strip()

    establishments = SanitaryEstablishment.objects.select_related("business_type").filter(is_archived=False)

    if search:
        establishments = establishments.filter(
            Q(business_name__icontains=search)
            | Q(owner_name__icontains=search)
            | Q(business_type__name__icontains=search)
            | Q(barangay__icontains=search)
        )

    if permit_status and permit_status != "all":
        establishments = establishments.filter(permit_status=permit_status)

    permit_counts = get_permit_status_counts(SanitaryEstablishment.objects.filter(is_archived=False))

    return {
        "summary": {
            "active": permit_counts["active"],
            "renewalDue": permit_counts["renewal_due"],
            "conditional": permit_counts["conditional"],
            "suspended": permit_counts["suspended"],
            "noPermit": permit_counts["no_permit"],
        },
        "rows": SanitaryEstablishmentSerializer(
            with_establishment_rollups(establishments),
            many=True,
        ).data,
    }


def build_sanitation_renewals_payload(params=None):
    ensure_initial_sanitation_data()

    params = params or {}
    search = (params.get("search") or "").strip()
    stage = (params.get("stage") or "").strip()
    business_type_id = (params.get("business_type_id") or "").strip()
    barangay = (params.get("barangay") or "").strip()
    payment_status = (params.get("payment_status") or "").strip()

    renewals = SanitaryPermitRenewal.objects.select_related(
        "establishment",
        "establishment__business_type",
    ).all()

    if search:
        renewals = renewals.filter(
            Q(renewal_id__icontains=search)
            | Q(permit_number__icontains=search)
            | Q(establishment__business_name__icontains=search)
            | Q(establishment__owner_name__icontains=search)
        )

    if stage and stage != "all":
        renewals = renewals.filter(stage=stage)

    if business_type_id and business_type_id != "all":
        renewals = renewals.filter(establishment__business_type_id=business_type_id)

    if barangay and barangay != "all":
        renewals = renewals.filter(establishment__barangay=barangay)

    if payment_status and payment_status != "all":
        renewals = renewals.filter(payment_status=payment_status)

    all_renewals = SanitaryPermitRenewal.objects.filter(establishment__is_archived=False)
    today = timezone.localdate()
    due_limit = today + timedelta(days=30)

    stage_counts = {
        item["stage"]: item["total"]
        for item in all_renewals.values("stage").annotate(total=Count("id"))
    }

    return {
        "filters": {
            "search": search,
            "stage": stage or "all",
            "business_type_id": business_type_id or "all",
            "barangay": barangay or "all",
            "payment_status": payment_status or "all",
        },
        "summary": {
            "totalRenewals": all_renewals.count(),
            "dueForRenewal": all_renewals.filter(
                expiration_date__gte=today,
                expiration_date__lte=due_limit,
            ).exclude(stage=RENEWAL_STAGE_RELEASED).count(),
            "inProgress": all_renewals.exclude(
                stage__in=[RENEWAL_STAGE_RELEASED, RENEWAL_STAGE_LAPSED]
            ).count(),
            "expired": all_renewals.filter(
                Q(stage=RENEWAL_STAGE_LAPSED) | Q(expiration_date__lt=today)
            ).exclude(stage=RENEWAL_STAGE_RELEASED).count(),
            "released": all_renewals.filter(stage=RENEWAL_STAGE_RELEASED).count(),
        },
        "stageCounts": [
            {
                "stage": value,
                "label": label,
                "count": stage_counts.get(value, 0),
            }
            for value, label in SanitaryPermitRenewal._meta.get_field("stage").choices
        ],
        "barangays": sorted(
            set(SanitaryEstablishment.objects.values_list("barangay", flat=True))
        ),
        "rows": SanitaryPermitRenewalSerializer(renewals, many=True).data,
    }


def generate_renewal_id():
    year = timezone.localdate().year
    prefix = f"RNW-{year}-"
    latest = (
        SanitaryPermitRenewal.objects.filter(renewal_id__startswith=prefix)
        .order_by("-renewal_id")
        .first()
    )
    next_number = 1

    if latest:
        try:
            next_number = int(latest.renewal_id.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            next_number = SanitaryPermitRenewal.objects.count() + 1

    while True:
        renewal_id = f"{prefix}{next_number:04d}"
        if not SanitaryPermitRenewal.objects.filter(renewal_id=renewal_id).exists():
            return renewal_id
        next_number += 1


def generate_complaint_id():
    year = timezone.localdate().year
    prefix = f"CMP-{year}-"
    latest = (
        SanitaryComplaint.objects.filter(complaint_id__startswith=prefix)
        .order_by("-complaint_id")
        .first()
    )
    next_number = 1

    if latest:
        try:
            next_number = int(latest.complaint_id.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            next_number = SanitaryComplaint.objects.count() + 1

    while True:
        complaint_id = f"{prefix}{next_number:04d}"
        if not SanitaryComplaint.objects.filter(complaint_id=complaint_id).exists():
            return complaint_id
        next_number += 1


def grouped_counts(queryset, field):
    return [
        {
            "name": item[field] or "Unspecified",
            "total": item["total"],
        }
        for item in queryset.values(field).annotate(total=Count("id")).order_by("-total", field)
    ]


def build_complaint_summary(establishments=None):
    complaints = SanitaryComplaint.objects.all()

    if establishments is not None:
        complaints = complaints.filter(establishment_id__in=establishments.values("id"))

    counts = complaints.aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(status=COMPLAINT_STATUS_PENDING)),
        investigating=Count("id", filter=Q(status=COMPLAINT_STATUS_INVESTIGATING)),
        resolved=Count("id", filter=Q(status=COMPLAINT_STATUS_RESOLVED)),
        rejected=Count("id", filter=Q(status=COMPLAINT_STATUS_REJECTED)),
        high_priority=Count("id", filter=Q(priority=COMPLAINT_PRIORITY_HIGH)),
    )
    return {
        "summary": {
            "total": counts["total"],
            "pending": counts["pending"],
            "investigating": counts["investigating"],
            "resolved": counts["resolved"],
            "rejected": counts["rejected"],
            "highPriority": counts["high_priority"],
        },
        "byCategory": grouped_counts(complaints, "category")[:8],
        "byStatus": grouped_counts(complaints, "status"),
    }


def build_requirement_tracker(establishments):
    counts = establishments.aggregate(
        no_permit=Count(
            "id",
            filter=Q(has_permit=False) | Q(permit_status=PERMIT_STATUS_NO_PERMIT),
        ),
        for_completion=Count(
            "id",
            filter=Q(compliance_status=SANITARY_STATUS_FOR_COMPLETION),
        ),
        violation=Count("id", filter=Q(compliance_status=SANITARY_STATUS_VIOLATION)),
        upcoming=Count("id", filter=Q(compliance_status=SANITARY_STATUS_UPCOMING)),
    )

    return [
        {
            "name": "No permit record",
            "total": counts["no_permit"],
        },
        {
            "name": "For completion",
            "total": counts["for_completion"],
        },
        {
            "name": "Failed / violation",
            "total": counts["violation"],
        },
        {
            "name": "Upcoming inspection",
            "total": counts["upcoming"],
        },
    ]


def build_inspection_schedule(establishments=None):
    today = timezone.localdate()
    inspections = SanitaryInspection.objects.select_related(
        "establishment",
        "establishment__business_type",
    )

    if establishments is not None:
        inspections = inspections.filter(establishment_id__in=establishments.values("id"))

    return {
        "today": SanitaryInspectionSerializer(
            inspections.filter(next_due_date=today)[:6],
            many=True,
        ).data,
        "upcoming": SanitaryInspectionSerializer(
            inspections.filter(next_due_date__gt=today).order_by("next_due_date")[:8],
            many=True,
        ).data,
        "overdue": SanitaryInspectionSerializer(
            inspections.filter(next_due_date__lt=today).order_by("next_due_date")[:8],
            many=True,
        ).data,
    }


def build_barangay_hotspots(establishments):
    risk_counts = (
        establishments.filter(
            Q(compliance_status=SANITARY_STATUS_VIOLATION)
            | Q(compliance_status=SANITARY_STATUS_FOR_COMPLETION)
            | Q(compliance_status=SANITARY_STATUS_NO_PERMIT)
            | Q(permit_status=PERMIT_STATUS_SUSPENDED)
        )
        .values("barangay")
        .annotate(total=Count("id"))
        .order_by("-total", "barangay")[:8]
    )
    complaint_counts = {
        item["barangay"]: item["total"]
        for item in SanitaryComplaint.objects.filter(
            establishment_id__in=establishments.values("id")
        )
        .values("barangay")
        .annotate(total=Count("id"))
    }

    return [
        {
            "barangay": item["barangay"] or "Unspecified",
            "sanitationConcerns": item["total"],
            "complaints": complaint_counts.get(item["barangay"], 0),
            "riskScore": item["total"] + complaint_counts.get(item["barangay"], 0),
        }
        for item in risk_counts
    ]


def build_renewal_alert_summary(establishments=None):
    today = timezone.localdate()
    due_limit = today + timedelta(days=30)
    renewals = SanitaryPermitRenewal.objects.select_related(
        "establishment",
        "establishment__business_type",
    )

    if establishments is not None:
        renewals = renewals.filter(establishment_id__in=establishments.values("id"))

    return {
        "expiringSoon": SanitaryPermitRenewalSerializer(
            renewals.filter(
                expiration_date__gte=today,
                expiration_date__lte=due_limit,
            ).exclude(stage=RENEWAL_STAGE_RELEASED).order_by("expiration_date")[:8],
            many=True,
        ).data,
        "expired": SanitaryPermitRenewalSerializer(
            renewals.filter(expiration_date__lt=today)
            .exclude(stage=RENEWAL_STAGE_RELEASED)
            .order_by("expiration_date")[:8],
            many=True,
        ).data,
        "paymentPending": SanitaryPermitRenewalSerializer(
            renewals.filter(payment_status__in=[RENEWAL_PAYMENT_UNPAID, RENEWAL_PAYMENT_PARTIAL])
            .exclude(stage=RENEWAL_STAGE_RELEASED)
            .order_by("expiration_date")[:8],
            many=True,
        ).data,
    }


def build_needs_attention_list(establishments):
    rows = []
    establishments = attach_establishment_rollups(establishments)

    for establishment in establishments:
        open_complaints = getattr(establishment, "open_complaints_count", None)
        if open_complaints is None:
            open_complaints = establishment.complaints.exclude(
                status__in=[COMPLAINT_STATUS_RESOLVED, COMPLAINT_STATUS_REJECTED]
            ).count()

        latest_inspection_date = getattr(establishment, "latest_inspection_date", None)
        latest_inspection_next_due_date = getattr(
            establishment,
            "latest_inspection_next_due_date",
            None,
        )
        if (
            not getattr(establishment, "_establishment_rollups_attached", False)
            and latest_inspection_date is None
            and latest_inspection_next_due_date is None
        ):
            latest_inspection = current_inspection(establishment)
            if latest_inspection:
                latest_inspection_date = latest_inspection.inspection_date
                latest_inspection_next_due_date = latest_inspection.next_due_date

        score = 0
        reasons = []

        if establishment.compliance_status == SANITARY_STATUS_VIOLATION:
            score += 40
            reasons.append("Violation status")
        elif establishment.compliance_status == SANITARY_STATUS_FOR_COMPLETION:
            score += 25
            reasons.append("Pending requirements")

        if establishment.permit_status in [PERMIT_STATUS_SUSPENDED, PERMIT_STATUS_NO_PERMIT]:
            score += 30
            reasons.append("Permit enforcement issue")
        elif establishment.permit_status == PERMIT_STATUS_RENEWAL_DUE:
            score += 15
            reasons.append("Permit renewal due")

        if not establishment.has_permit:
            score += 25
            reasons.append("No permit on record")

        if open_complaints:
            score += min(open_complaints * 15, 45)
            reasons.append(f"{open_complaints} open complaint(s)")

        if latest_inspection_next_due_date:
            today = timezone.localdate()
            if latest_inspection_next_due_date < today:
                score += 20
                reasons.append("Inspection overdue")

        score = min(score, 100)

        if score:
            rows.append(
                {
                    "id": establishment.id,
                    "business_name": establishment.business_name,
                    "barangay": establishment.barangay,
                    "business_type_name": establishment.business_type.name,
                    "riskScore": score,
                    "riskLevel": "High Risk" if score >= 70 else "Medium Risk" if score >= 35 else "Low Risk",
                    "reasons": reasons,
                    "latestInspection": latest_inspection_date.isoformat()
                    if latest_inspection_date
                    else "",
                    "nextDueDate": latest_inspection_next_due_date.isoformat()
                    if latest_inspection_next_due_date
                    else "",
                }
            )

    return sorted(rows, key=lambda item: item["riskScore"], reverse=True)[:10]


def build_adviser_sanitation_questions(establishments, needs_attention=None):
    households = HouseholdSanitationRecord.objects.all()
    establishment_ids = establishments.values("id")
    inspections = SanitaryInspection.objects.select_related("establishment").filter(
        establishment_id__in=establishment_ids
    )
    complaints = SanitaryComplaint.objects.select_related("establishment").filter(
        establishment_id__in=establishment_ids
    )
    if needs_attention is None:
        needs_attention = build_needs_attention_list(
            with_establishment_rollups(establishments)
        )

    permit_status_text = ", ".join(
        f"{format_permit_status(item['permit_status'])}: {item['total']}"
        for item in establishments.values("permit_status").annotate(total=Count("id"))
    ) or "No permit records available."

    immediate = needs_attention[:5]
    latest_failed = inspections.exclude(status_after_inspection=SANITARY_STATUS_GOOD).first()
    repeated = (
        complaints.exclude(status__in=[COMPLAINT_STATUS_RESOLVED, COMPLAINT_STATUS_REJECTED])
        .values("establishment__business_name")
        .annotate(total=Count("id"))
        .filter(total__gte=2)
        .order_by("-total")
    )
    resolved_complaints = complaints.filter(
        status=COMPLAINT_STATUS_RESOLVED,
        resolved_date__isnull=False,
    )
    resolution_days = [
        (item.resolved_date - item.reported_date).days for item in resolved_complaints
    ]
    average_resolution = (
        round(sum(resolution_days) / len(resolution_days), 1)
        if resolution_days
        else 0
    )
    likely_compliant = establishments.filter(
        has_permit=True,
        permit_status__in=[PERMIT_STATUS_ACTIVE, PERMIT_STATUS_RENEWAL_DUE],
    ).exclude(compliance_status=SANITARY_STATUS_VIOLATION)[:5]
    top_7_household_risk_barangay = top_n_sanitation_group(
        households.filter(status__in=[HOUSEHOLD_STATUS_VIOLATION, HOUSEHOLD_STATUS_FOR_COMPLETION]),
        "barangay", limit=7
    )
    household_risk_barangay = top_sanitation_group(
        households.filter(status__in=[HOUSEHOLD_STATUS_VIOLATION, HOUSEHOLD_STATUS_FOR_COMPLETION]),
        "barangay",
    )
    household_profile = build_household_barangay_profile(households)
    priority_households = sorted(
        HouseholdSanitationRecordSerializer(households, many=True).data,
        key=lambda item: item["risk_score"],
        reverse=True,
    )[:5]
    factor_counts = {
        "unsafe water source": households.filter(water_level=HOUSEHOLD_WATER_LEVEL_1).count(),
        "unavailable toilet facility": households.filter(toilet_type=HOUSEHOLD_TOILET_NONE).count(),
        "improper waste disposal": households.filter(
            waste_disposal__in=[HOUSEHOLD_WASTE_BURNED, HOUSEHOLD_WASTE_DUMPED]
        ).count(),
    }
    top_factor = max(factor_counts.items(), key=lambda item: item[1]) if factor_counts else ("", 0)
    geographic_hotspot = build_combined_geographic_hotspots(establishments, households)

    # New Household metrics
    top_5_safe_toilet = top_n_sanitation_group(
        households.exclude(toilet_type=HOUSEHOLD_TOILET_NONE),
        "barangay", limit=5
    )
    top_5_no_water = top_n_sanitation_group(
        households.filter(water_level=HOUSEHOLD_WATER_LEVEL_1),
        "barangay", limit=5
    )
    
    total_hh = households.count()
    good_hh = households.filter(status=HOUSEHOLD_STATUS_GOOD).count()
    hh_compliance_rate = round((good_hh / total_hh) * 100, 1) if total_hh else 0

    waste_data = [
        {"name": "Collected", "total": households.filter(waste_disposal=HOUSEHOLD_WASTE_COLLECTED).count()},
        {"name": "Composted", "total": households.filter(waste_disposal=HOUSEHOLD_WASTE_COMPOSTED).count()},
        {"name": "Burned", "total": households.filter(waste_disposal=HOUSEHOLD_WASTE_BURNED).count()},
        {"name": "Dumped", "total": households.filter(waste_disposal=HOUSEHOLD_WASTE_DUMPED).count()}
    ]

    return build_sanitation_question_answers(establishments) + [
        {
            "id": "household_safe_toilet_barangays",
            "question": "Which barangays have the highest number of households with safe toilet facilities?",
            "answer": format_sanitation_top_answer(top_5_safe_toilet[0], total_hh, "households") if top_5_safe_toilet else "No data available.",
            "chart_data": top_5_safe_toilet,
            "visual": "household_safe_toilet_barangays",
        },
        {
            "id": "household_no_water_barangays",
            "question": "Which barangays have the highest number of households lacking access to piped water?",
            "answer": format_sanitation_top_answer(top_5_no_water[0], total_hh, "households") if top_5_no_water else "No data available.",
            "chart_data": top_5_no_water,
            "visual": "household_no_water_barangays",
        },
        {
            "id": "household_compliance_rate",
            "question": "What is the overall sanitation compliance rate among monitored households?",
            "answer": f"Good Standing: {good_hh}, Total: {total_hh}, Rate: {hh_compliance_rate}",
            "visual": "household_compliance_rate",
        },
        {
            "id": "household_waste_distribution",
            "question": "What is the distribution of waste disposal methods used by households?",
            "answer": "Waste distribution analysis",
            "chart_data": waste_data,
            "visual": "household_waste_distribution",
        },
        {
            "id": "household_poor_barangays",
            "question": "Which barangays have the highest number of households with poor sanitation conditions?",
            "answer": format_sanitation_top_answer(household_risk_barangay, households.count(), "household concern records"),
            "chart_data": top_7_household_risk_barangay,
            "visual": "household_risk_barangay",
        },
        {
            "id": "household_profile",
            "question": "What is the household sanitation profile of each barangay based on toilet facility, water access, and waste disposal method?",
            "answer": household_profile[0]["summary"] if household_profile else "No household profile data available.",
            "visual": "household_profile",
        },
        {
            "id": "priority_households",
            "question": "Which households should be prioritized for sanitary monitoring based on their sanitation risk level?",
            "answer": ", ".join(
                f"{item['household_head']} ({item['risk_level']})"
                for item in priority_households
            )
            or "No priority households found.",
            "visual": "priority_households",
        },
        {
            "id": "risk_factor",
            "question": "Which household sanitation factor contributes most to high risk: unsafe water source, unavailable toilet facility, or improper waste disposal?",
            "answer": f"{top_factor[0].title()} contributes the most with {top_factor[1]} household record(s).",
            "chart_data": [
                {"name": "Unsafe Water Source", "total": factor_counts["unsafe water source"]},
                {"name": "No Toilet Facility", "total": factor_counts["unavailable toilet facility"]},
                {"name": "Improper Waste Disposal", "total": factor_counts["improper waste disposal"]},
            ],
            "visual": "risk_factor",
        },
        {
            "id": "geographic_risk",
            "question": "Where are the sanitation risk areas located geographically based on household, establishment, inspection, and violation records?",
            "answer": ", ".join(
                f"{item['barangay']} ({item['riskScore']})"
                for item in geographic_hotspot[:5]
            )
            or "No geographic risk hotspot data found.",
            "visual": "risk_map",
        },
    ]


def build_household_barangay_profile(households):
    rows = []

    for item in households.values("barangay").annotate(
        total=Count("id"),
        safe_toilet=Count("id", filter=~Q(toilet_type=HOUSEHOLD_TOILET_NONE)),
        water_access=Count("id", filter=~Q(water_level=HOUSEHOLD_WATER_LEVEL_1)),
        proper_waste=Count(
            "id",
            filter=Q(
                waste_disposal__in=[
                    HOUSEHOLD_WASTE_COLLECTED,
                    HOUSEHOLD_WASTE_COMPOSTED,
                ]
            ),
        ),
    ):
        barangay = item["barangay"] or "Unspecified"
        total = item["total"]
        safe_toilet = item["safe_toilet"]
        water_access = item["water_access"]
        proper_waste = item["proper_waste"]

        rows.append(
            {
                "barangay": barangay,
                "total": total,
                "safeToilet": safe_toilet,
                "waterAccess": water_access,
                "properWaste": proper_waste,
                "summary": f"{barangay}: {safe_toilet}/{total} with toilet, {water_access}/{total} with safer water access, {proper_waste}/{total} with proper waste disposal.",
            }
        )

    return sorted(rows, key=lambda item: item["barangay"])


def build_combined_geographic_hotspots(establishments, households):
    scores = {}

    for row in build_barangay_hotspots(establishments):
        scores[row["barangay"]] = scores.get(row["barangay"], 0) + row["riskScore"]

    for item in households:
        score = 0
        if item.status == HOUSEHOLD_STATUS_VIOLATION:
            score += 3
        if item.status == HOUSEHOLD_STATUS_FOR_COMPLETION:
            score += 2
        if item.toilet_type == HOUSEHOLD_TOILET_NONE:
            score += 2
        if item.water_level == HOUSEHOLD_WATER_LEVEL_1:
            score += 1
        if item.waste_disposal in [HOUSEHOLD_WASTE_BURNED, HOUSEHOLD_WASTE_DUMPED]:
            score += 1
        scores[item.barangay] = scores.get(item.barangay, 0) + score

    return [
        {"barangay": barangay, "riskScore": score}
        for barangay, score in sorted(scores.items(), key=lambda item: item[1], reverse=True)
    ]


def renewal_covers_sanitary_permit(renewal):
    """The establishment's permit fields are the SANITARY permit. A Health Permit renewal has no
    fields of its own there, so it is recorded on the renewal only."""
    return (renewal.permit_type or "").strip().lower() != "health permit"


def open_renewal_for(establishment, permit_type):
    """The establishment's newest renewal of this permit type that is not Released, or None.
    Lapsed counts as open: advancing it still leads to Released."""
    wanted = (permit_type or "").strip().lower()
    candidates = SanitaryPermitRenewal.objects.filter(establishment=establishment).exclude(
        stage=RENEWAL_STAGE_RELEASED).order_by("-created_at", "-id")
    return next((row for row in candidates if row.permit_type.strip().lower() == wanted), None)


def advance_renewal_stage(renewal):
    was_released = renewal.stage == RENEWAL_STAGE_RELEASED
    if renewal.stage == RENEWAL_STAGE_LAPSED:
        renewal.stage = RENEWAL_STAGE_APPLICATION_FILED
    elif renewal.stage == RENEWAL_STAGE_PAYMENT_PENDING:
        renewal.stage = RENEWAL_STAGE_APPROVED
    elif renewal.stage in RENEWAL_STAGE_ORDER:
        index = RENEWAL_STAGE_ORDER.index(renewal.stage)
        renewal.stage = RENEWAL_STAGE_ORDER[min(index + 1, len(RENEWAL_STAGE_ORDER) - 1)]

    renewal.progress = RENEWAL_STAGE_PROGRESS.get(renewal.stage, renewal.progress)
    if renewal.stage == RENEWAL_STAGE_RELEASED:
        renewal.released_at = renewal.released_at or timezone.localdate()
    fields = ["stage", "progress", "updated_at"]
    if renewal.stage == RENEWAL_STAGE_RELEASED:
        fields.append("released_at")
    renewal.save(update_fields=fields)
    renewal.refresh_from_db(fields=["payment_status", "renewal_fee"])

    if renewal.stage == RENEWAL_STAGE_RELEASED and not was_released:
        sync_establishment_after_renewal_release(renewal)

    return renewal


def mark_renewal_paid(renewal, payment_method="", or_number=""):
    renewal.payment_status = RENEWAL_PAYMENT_PAID
    note_parts = []
    if payment_method:
        note_parts.append(f"Method: {payment_method}")
    if or_number:
        note_parts.append(f"OR#: {or_number}")
    if note_parts:
        renewal.remarks = (
            (renewal.remarks or "").strip()
            + f"\n[Payment Confirmed: {', '.join(note_parts)} on {timezone.localdate()}]"
        ).strip()

    # If currently at payment_pending, advance automatically to approved!
    if renewal.stage == RENEWAL_STAGE_PAYMENT_PENDING:
        renewal.stage = RENEWAL_STAGE_APPROVED
        renewal.progress = RENEWAL_STAGE_PROGRESS.get(renewal.stage, 86)

    renewal.save()
    return renewal


def mark_renewal_unpaid(renewal):
    renewal.payment_status = RENEWAL_PAYMENT_UNPAID
    renewal.save()
    return renewal


def resolve_overdue_renewal(renewal):
    today = timezone.localdate()
    renewal.expiration_date = add_one_year(today)
    if renewal.stage == RENEWAL_STAGE_LAPSED:
        renewal.stage = RENEWAL_STAGE_APPLICATION_FILED
    renewal.progress = RENEWAL_STAGE_PROGRESS.get(renewal.stage, 29)
    renewal.remarks = (
        (renewal.remarks or "").strip()
        + f"\n[Overdue Cleared & Validity Extended to {renewal.expiration_date} on {today}]"
    ).strip()
    renewal.save(update_fields=["expiration_date", "stage", "progress", "remarks", "updated_at"])
    renewal.refresh_from_db(fields=["payment_status", "renewal_fee"])

    if not renewal_covers_sanitary_permit(renewal):
        return renewal
    establishment = renewal.establishment
    establishment.permit_expiry_date = renewal.expiration_date
    establishment.permit_status = PERMIT_STATUS_ACTIVE
    establishment.save(update_fields=["permit_expiry_date", "permit_status", "updated_at"])
    return renewal


def sync_renewal_progress(renewal, *, was_released=None):
    """Keeps progress and the release date in step with the stage. The establishment's permit is
    renewed only on the way INTO Released. `was_released`: whether the stored renewal was already
    Released before this write; when not given, a Released renewal that already carries its
    release date counts as already released."""
    if was_released is None:
        was_released = renewal.stage == RENEWAL_STAGE_RELEASED and renewal.released_at is not None
    renewal.progress = RENEWAL_STAGE_PROGRESS.get(renewal.stage, renewal.progress)

    if renewal.stage == RENEWAL_STAGE_RELEASED:
        renewal.released_at = renewal.released_at or timezone.localdate()

    fields = ["stage", "progress", "updated_at"]
    if renewal.stage == RENEWAL_STAGE_RELEASED:
        fields.append("released_at")
    renewal.save(update_fields=fields)
    renewal.refresh_from_db(fields=["payment_status", "renewal_fee"])

    if renewal.stage == RENEWAL_STAGE_RELEASED and not was_released:
        sync_establishment_after_renewal_release(renewal)

    return renewal


def sync_establishment_after_renewal_release(renewal):
    if not renewal_covers_sanitary_permit(renewal):
        return
    establishment = renewal.establishment
    released_at = renewal.released_at or timezone.localdate()

    establishment.has_permit = True
    # A renewal with no number of its own never blanks the recorded one.
    if renewal.permit_number.strip():
        establishment.permit_number = renewal.permit_number
    establishment.permit_issued_date = released_at
    establishment.permit_expiry_date = add_one_year(
        max(renewal.expiration_date, released_at)
    )
    establishment.permit_status = PERMIT_STATUS_ACTIVE

    # Renewal paperwork changes permit validity, never inspection compliance.
    # Narrow writes also preserve a newer result on an earlier-loaded instance.
    establishment.save(update_fields=["has_permit", "permit_number", "permit_issued_date",
                                      "permit_expiry_date", "permit_status", "updated_at"])


def add_one_year(value):
    try:
        return value.replace(year=value.year + 1)
    except ValueError:
        return value + timedelta(days=365)


def add_months(date, months):
    """Shift a date by whole months, clamping to the end of a shorter month."""
    total = date.month - 1 + months
    year = date.year + total // 12
    month = total % 12 + 1
    day = min(date.day, calendar.monthrange(year, month)[1])
    return date.replace(year=year, month=month, day=day)


# One shared rule for every client and for the server.
INSPECTION_FREQUENCY_MONTHS = {
    SANITARY_FREQUENCY_MONTHLY: 1,
    SANITARY_FREQUENCY_QUARTERLY: 3,
    SANITARY_FREQUENCY_ANNUAL: 12,
}


def suggested_next_due_date(inspection_date, frequency):
    """The next due date for an inspection, or None for an unknown frequency.

    An unrecognised frequency yields no suggestion rather than a silent
    monthly one, so a misconfigured business type is visible instead of
    quietly producing a wrong schedule.
    """
    months = INSPECTION_FREQUENCY_MONTHS.get(frequency)
    if not inspection_date or months is None:
        return None
    return add_months(inspection_date, months)


def apply_default_next_due_date(inspection):
    """Fill in a final inspection's next due date when the client omitted it.

    A date sent by the client always wins, and drafts are left alone because
    they are not a scheduled result yet.
    """
    if inspection.is_draft or inspection.next_due_date:
        return

    business_type = getattr(inspection.establishment, "business_type", None)
    suggested = suggested_next_due_date(
        inspection.inspection_date,
        getattr(business_type, "inspection_frequency", None),
    )
    if suggested:
        inspection.next_due_date = suggested
        inspection.save(update_fields=["next_due_date"])


def lock_inspection_for_write(inspection_id, new_establishment_id=None):
    """Lock the establishment(s) by id, then the inspection; return it fresh, or None.

    Must run inside the write's transaction. This is the order of every inspection
    write: never lock an establishment after its inspection. If the inspection moved
    while we waited, the savepoint releases those locks and we try again.
    """
    lock_requirement_catalogue()
    while True:
        with transaction.atomic():
            establishment_ids = set(
                SanitaryInspection.objects.filter(pk=inspection_id)
                .values_list("establishment_id", flat=True)
            )
            if not establishment_ids:
                return None
            if new_establishment_id is not None:
                establishment_ids.add(new_establishment_id)
            locked = {
                row.pk: row
                for row in SanitaryEstablishment.objects.select_for_update()
                .filter(pk__in=establishment_ids)
                .order_by("pk")
            }
            inspection = (
                SanitaryInspection.objects.select_for_update()
                .order_by()
                .filter(pk=inspection_id)
                .first()
            )
            if inspection is None:
                return None
            if inspection.establishment_id in locked:
                inspection.establishment = locked[inspection.establishment_id]
                return inspection
            transaction.set_rollback(True)


def sync_establishment_after_inspection(inspection, actor=None):
    # A draft is work in progress, not a result. It must not change the
    # establishment's compliance status, and must not raise a
    # violation notification. Finalizing the draft runs this for real.
    if inspection.is_draft:
        return

    with transaction.atomic():
        establishment = SanitaryEstablishment.objects.select_for_update().get(
            pk=inspection.establishment_id
        )
        current = current_inspection(establishment)
        # Only the current inspection's result describes the establishment.
        if current is None or current.pk != inspection.pk:
            return

        previous_status = establishment.compliance_status
        new_status = current.status_after_inspection

        establishment.compliance_status = new_status

        # An inspection never changes the permit (owner decision, SAN-28 B4d): renewal
        # release, enforcement and staff edits do. So never list permit_status here.
        establishment.save(update_fields=["compliance_status", "updated_at"])
        inspection.establishment = establishment

        if new_status == SANITARY_STATUS_VIOLATION and previous_status != SANITARY_STATUS_VIOLATION:
            from . import notifications
            # Through notify_safely: a notice that cannot be made never fails the finalization.
            notifications.notify_safely(
                lambda subject: notifications.notify_violation(subject, inspection=inspection, actor=actor),
                establishment,
            )


def build_sanitation_question_answers(establishments):
    total = establishments.count()
    # Never-inspected establishments have no finding, so they belong in neither
    # side of the compliance rate. Counting them as non-compliant would be as
    # wrong as counting them as compliant.
    not_yet_inspected = establishments.filter(
        compliance_status=SANITARY_STATUS_NOT_YET_INSPECTED
    ).count()
    inspected_total = total - not_yet_inspected
    good = establishments.filter(compliance_status=SANITARY_STATUS_GOOD).count()
    for_completion = establishments.filter(
        compliance_status=SANITARY_STATUS_FOR_COMPLETION
    ).count()
    upcoming = establishments.filter(compliance_status=SANITARY_STATUS_UPCOMING).count()
    violation = establishments.filter(compliance_status=SANITARY_STATUS_VIOLATION).count()
    no_permit = establishments.filter(compliance_status=SANITARY_STATUS_NO_PERMIT).count()
    without_permit = establishments.filter(has_permit=False).count()
    compliance_rate = (
        round((good / inspected_total) * 100, 1) if inspected_total else 0
    )
    top_type = top_sanitation_group(establishments, "business_type__name")
    top_7_type = top_n_sanitation_group(establishments, "business_type__name", limit=7)
    top_violation_type = top_sanitation_group(
        establishments.filter(compliance_status=SANITARY_STATUS_VIOLATION),
        "business_type__name",
    )
    top_7_violation_type = top_n_sanitation_group(
        establishments.filter(compliance_status=SANITARY_STATUS_VIOLATION),
        "business_type__name",
        limit=7,
    )
    top_5_barangay_risk = top_n_sanitation_group(
        establishments.filter(
            Q(compliance_status=SANITARY_STATUS_VIOLATION)
            | Q(compliance_status=SANITARY_STATUS_FOR_COMPLETION)
            | Q(compliance_status=SANITARY_STATUS_NO_PERMIT)
        ),
        "barangay", limit=5
    )
    top_barangay_risk = top_sanitation_group(
        establishments.filter(
            Q(compliance_status=SANITARY_STATUS_VIOLATION)
            | Q(compliance_status=SANITARY_STATUS_FOR_COMPLETION)
            | Q(compliance_status=SANITARY_STATUS_NO_PERMIT)
        ),
        "barangay",
    )
    top_no_permit_type = top_sanitation_group(
        establishments.filter(Q(has_permit=False) | Q(permit_status=PERMIT_STATUS_NO_PERMIT)),
        "business_type__name",
    )
    permit_status = establishments.values("permit_status").annotate(total=Count("id"))
    permit_summary = ", ".join(
        f"{format_permit_status(item['permit_status'])}: {item['total']}"
        for item in permit_status
    ) or "No permit records yet"
    monthly_queue = establishments.filter(
        business_type__inspection_frequency="monthly",
        compliance_status__in=[
            SANITARY_STATUS_UPCOMING,
            SANITARY_STATUS_FOR_COMPLETION,
            SANITARY_STATUS_VIOLATION,
            SANITARY_STATUS_NO_PERMIT,
        ],
    ).count()
    quarterly_queue = establishments.filter(
        business_type__inspection_frequency="quarterly",
        compliance_status__in=[
            SANITARY_STATUS_UPCOMING,
            SANITARY_STATUS_FOR_COMPLETION,
            SANITARY_STATUS_VIOLATION,
            SANITARY_STATUS_NO_PERMIT,
        ],
    ).count()
    annual_queue = establishments.filter(
        business_type__inspection_frequency="annual",
        compliance_status__in=[
            SANITARY_STATUS_UPCOMING,
            SANITARY_STATUS_FOR_COMPLETION,
            SANITARY_STATUS_VIOLATION,
            SANITARY_STATUS_NO_PERMIT,
        ],
    ).count()
    urgent = list(
        establishments.filter(
            Q(compliance_status=SANITARY_STATUS_VIOLATION)
            | Q(compliance_status=SANITARY_STATUS_NO_PERMIT)
            | Q(permit_status=PERMIT_STATUS_SUSPENDED)
        )
        .order_by("business_name")
        .values_list("business_name", flat=True)[:5]
    )

    return [
        {
            "id": "monitored_establishments",
            "question": "How many establishments are currently monitored by the sanitation office?",
            "answer": f"The system monitors {total} establishments in the selected scope.",
        },
        {
            "id": "compliance_rate",
            "question": "What percentage of establishments are in good sanitary standing?",
            "answer": f"{good} out of {total} establishments are in good standing, giving a compliance rate of {compliance_rate}%.",
        },
        {
            "id": "largest_business_type",
            "question": "Which business type has the highest number of monitored establishments?",
            "answer": format_sanitation_top_answer(top_type, total, "establishments"),
            "chart_data": top_7_type,
        },
        {
            "id": "violation_business_type",
            "question": "Which business type has the highest number of sanitation violations or complaints?",
            "answer": format_sanitation_top_answer(top_violation_type, violation, "violation records"),
            "chart_data": top_7_violation_type,
        },
        {
            "id": "requirements_queue",
            "question": "How many establishments still have pending requirements or incomplete compliance?",
            "answer": f"{for_completion} establishments are marked for completion and {upcoming} are queued for upcoming inspection.",
        },
        {
            "id": "permit_gap",
            "question": "How many establishments have no permit or missing permit records?",
            "answer": f"{without_permit} establishments have no permit flag, while {no_permit} are classified under no-permit compliance status.",
        },
        {
            "id": "permit_status",
            "question": "What is the current status distribution of sanitary permits?",
            "answer": permit_summary,
        },
        {
            "id": "barangay_risk",
            "question": "Which barangay has the highest sanitation concern count?",
            "answer": format_sanitation_top_answer(top_barangay_risk, total, "concern records"),
            "chart_data": top_5_barangay_risk,
        },
        {
            "id": "inspection_frequency_queue",
            "question": "Which inspection frequency queue needs more attention?",
            "answer": f"Monthly queue: {monthly_queue}; quarterly queue: {quarterly_queue}; annual queue: {annual_queue}.",
        },
        {
            "id": "urgent_attention",
            "question": "Which establishments require immediate follow-up because of violation, no-permit, or suspended status?",
            "answer": (
                "Immediate follow-up list: " + ", ".join(urgent)
                if urgent
                else "No establishments currently require immediate follow-up."
            ),
        },
    ]



def top_n_sanitation_group(queryset, group_field, limit=5):
    items = (
        queryset.values(group_field)
        .annotate(total=Count("id"))
        .order_by("-total", group_field)[:limit]
    )
    return [
        {"name": item.get(group_field) or "Unspecified", "total": item["total"] or 0}
        for item in items
    ]

def top_sanitation_group(queryset, group_field):
    item = (
        queryset.values(group_field)
        .annotate(total=Count("id"))
        .order_by("-total", group_field)
        .first()
    )

    if not item:
        return {"name": "", "total": 0}

    return {"name": item.get(group_field) or "Unspecified", "total": item["total"] or 0}


def format_sanitation_top_answer(item, denominator, unit):
    if not item.get("name"):
        return "No matching sanitation records are available yet."

    percentage = round((item["total"] / denominator) * 100, 1) if denominator else 0
    return f"{item['name']} leads with {item['total']} {unit}, equal to {percentage}% of the selected total."


def format_permit_status(value):
    labels = {
        PERMIT_STATUS_ACTIVE: "Active",
        PERMIT_STATUS_RENEWAL_DUE: "Renewal due",
        PERMIT_STATUS_CONDITIONAL: "Conditional",
        PERMIT_STATUS_SUSPENDED: "Suspended",
        PERMIT_STATUS_NO_PERMIT: "No permit",
    }
    return labels.get(value, value or "Unspecified")
