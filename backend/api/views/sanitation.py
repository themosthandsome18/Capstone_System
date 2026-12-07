import json
from functools import wraps

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from api.models import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_UPDATE,
    MODULE_SANITATION,
    RENEWAL_STAGE_RELEASED,
    ROLE_ADMIN,
    ROLE_SANITATION,
    SANITATION_ACCOUNT_OFFICE,
    SANITATION_ACCOUNT_UNCLASSIFIED,
    SANITATION_FIELD_ACCOUNT_TYPES,
    Barangay,
    HouseholdSanitationRecord,
    SanitaryBusinessType,
    SanitaryComplaint,
    SanitaryEstablishment,
    SanitaryInspection,
    SanitaryPermitRenewal,
    UserProfile,
)
from api.permissions import module_required
from api.services.public_reporting import PublicSubmissionDeletionProtected, RETENTION_MESSAGE
from api.seeders import (
    ensure_initial_barangays,
    ensure_initial_household_data,
    ensure_initial_sanitation_data,
)
from api.serializers import (
    BarangaySerializer,
    HouseholdSanitationRecordSerializer,
    SanitaryBusinessTypeSerializer,
    SanitaryComplaintSerializer,
    SanitaryEstablishmentSerializer,
    SanitaryEnforcementComplianceSerializer,
    SanitaryEnforcementIssuanceSerializer,
    SanitaryInspectionCreateSerializer,
    SanitaryInspectionSerializer,
    SanitaryPermitRenewalSerializer,
    SanitaryStaffSerializer,
)
from api.services import login_admission
from api.services.activity import log_activity, shorten_label
from api.services.notifications import notify_event_safely
from api.services.upload import (
    StorageServiceError,
    UploadValidationError,
    discard_stored_file,
    store_image_file,
)
from api.services.staff_accounts import (
    ACCESS_ADMIN,
    ACCESS_HEAD,
    ACCESS_MANAGER,
    ACCESS_NONE,
    ACCESS_READ_ONLY,
    ACCOUNT_TYPE_LABELS,
    add_head,
    allowed_account_types,
    can_manage,
    head_group_member_ids,
    in_head_group,
    remove_head,
    staff_access,
)
from api.services.establishment_retention import (
    ESTABLISHMENT_RETENTION_CODE, ESTABLISHMENT_RETENTION_MESSAGE,
)
from api.services.establishment_archive import (
    archived_response_body, can_archive, clean_reason, ensure_not_archived, set_archived,
)
from api.services.enforcement import issue_enforcement_stage, mark_enforcement_complied
from api.services.household import build_household_dashboard_payload
from api.services.tracking_codes import (
    ENCRYPTION_NOT_CONFIGURED_MESSAGE,
    NOT_CONFIGURED_MESSAGE,
    TrackingCodeEncryptionNotConfigured,
    TrackingCodeNotConfigured,
    TrackingCodeUnreadable,
    issue_tracking_code,
    reprintable_tracking_code,
)
from api.services.sanitation import (
    advance_renewal_stage,
    build_requirement_state,
    build_sanitation_complaints_payload,
    build_sanitation_dashboard_payload,
    build_sanitation_permits_payload,
    build_sanitation_renewals_payload,
    build_sanitation_reports_payload,
    build_sanitation_submissions_payload,
    generate_complaint_id,
    generate_renewal_id,
    mark_renewal_paid,
    mark_renewal_unpaid,
    open_renewal_for,
    resolve_overdue_renewal,
    apply_default_next_due_date,
    lock_inspection_for_write,
    sync_establishment_after_inspection,
    sync_renewal_progress,
    with_establishment_rollups,
)


@api_view(["GET"])
@module_required("sanitation")
def sanitation_bootstrap_data(request):
    ensure_initial_sanitation_data()

    return Response(
        {
            "businessTypes": SanitaryBusinessTypeSerializer(
                SanitaryBusinessType.objects.prefetch_related("requirements").all(),
                many=True,
            ).data,
            "establishments": SanitaryEstablishmentSerializer(
                with_establishment_rollups(
                    SanitaryEstablishment.objects.select_related("business_type", "tracking_code_issued_by", "archived_by").all()
                ).order_by("-updated_at", "-id"),
                many=True,
            ).data,
            "inspections": SanitaryInspectionSerializer(
                SanitaryInspection.objects.select_related(
                    "establishment",
                    "establishment__business_type",
                ).prefetch_related("checklist_items"),
                many=True,
            ).data,
            "dashboardData": build_sanitation_dashboard_payload(),
            "permitData": None,
            "renewalData": None,
            "complaintData": None,
            "submissionData": None,
            "reportData": None,
        }
    )


@api_view(["GET"])
@module_required("sanitation")
def sanitation_dashboard_data(request):
    return Response(build_sanitation_dashboard_payload())


@api_view(["GET"])
@module_required("sanitation")
def sanitation_business_type_list(request):
    ensure_initial_sanitation_data()

    business_types = SanitaryBusinessType.objects.prefetch_related("requirements").all()
    return Response(SanitaryBusinessTypeSerializer(business_types, many=True).data)


@api_view(["GET", "POST"])
@module_required("sanitation")
def sanitation_establishment_list(request):
    ensure_initial_sanitation_data()

    if request.method == "GET":
        establishments = with_establishment_rollups(
            SanitaryEstablishment.objects.select_related("business_type", "tracking_code_issued_by", "archived_by").all()
        ).order_by("-updated_at", "-id")
        return Response(SanitaryEstablishmentSerializer(establishments, many=True).data)

    serializer = SanitaryEstablishmentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    establishment = serializer.save()
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_CREATE,
        establishment,
        label=establishment.business_name,
        record_id=establishment.pk,
    )
    notify_event_safely("establishment_created", establishment, request.user)
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@module_required("sanitation")
def sanitation_establishment_detail(request, establishment_id):
    establishment = get_object_or_404(SanitaryEstablishment, pk=establishment_id)

    if request.method == "GET":
        return Response(SanitaryEstablishmentSerializer(establishment).data)

    if request.method == "DELETE":
        return Response({
            "code": ESTABLISHMENT_RETENTION_CODE,
            "detail": ESTABLISHMENT_RETENTION_MESSAGE,
        }, status=status.HTTP_409_CONFLICT)

    with transaction.atomic():
        # Archived records are read-only; decided on the locked row (archive may race this edit).
        establishment = SanitaryEstablishment.objects.select_for_update().get(pk=establishment.pk)
        if establishment.is_archived:
            return Response(archived_response_body(), status=status.HTTP_409_CONFLICT)
        serializer = SanitaryEstablishmentSerializer(
            establishment,
            data=request.data,
            partial=request.method == "PATCH",
            context={"actor": request.user},
        )
        serializer.is_valid(raise_exception=True)
        establishment = serializer.save()
        log_activity(
            request,
            MODULE_SANITATION,
            ACTION_UPDATE,
            establishment,
            label=establishment.business_name,
            record_id=establishment.pk,
        )
    return Response(serializer.data)


def _archive_view(request, establishment_id, archived):
    if not can_archive(request.user):
        return Response(
            {"detail": "Only an administrator, the Sanitation head or an Office account can archive or restore establishments."},
            status=status.HTTP_403_FORBIDDEN,
        )
    reason = ""
    if archived:
        data = request.data if isinstance(request.data, dict) else {}
        reason = clean_reason(data.get("reason"))
        if reason is None:
            return Response({"reason": "Send the reason as text of at most 500 characters."},
                            status=status.HTTP_400_BAD_REQUEST)
    establishment, _ = set_archived(request, establishment_id, archived, reason)
    establishment = SanitaryEstablishment.objects.select_related("business_type", "archived_by").get(pk=establishment.pk)
    return Response(SanitaryEstablishmentSerializer(establishment).data)


@api_view(["POST"])
@module_required("sanitation")
def sanitation_establishment_archive(request, establishment_id):
    """Archive (never delete): body {"reason": "..."} optional. Idempotent."""
    return _archive_view(request, establishment_id, True)


@api_view(["POST"])
@module_required("sanitation")
def sanitation_establishment_unarchive(request, establishment_id):
    """Restore an archived establishment. Idempotent."""
    return _archive_view(request, establishment_id, False)


@api_view(["GET"])
@module_required("sanitation")
def sanitation_establishment_requirement_state(request, establishment_id):
    # Pre-fill for web and mobile. Read-only: no seeding and no activity entry.
    establishment = get_object_or_404(SanitaryEstablishment, pk=establishment_id)
    return Response(build_requirement_state(establishment, staff_prefill=True))


@api_view(["POST"])
@module_required("sanitation")
def sanitation_establishment_enforcement_stage(request, establishment_id):
    serializer = SanitaryEnforcementIssuanceSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    establishment, event = issue_enforcement_stage(
        establishment_id, request.user, **serializer.validated_data,
    )
    return Response({
        "id": establishment.pk,
        "enforcement_stage": establishment.enforcement_stage,
        "enforcement_stage_label": establishment.get_enforcement_stage_display(),
        "changed": event is not None,
        "event_id": event.pk if event else None,
        "issued_at": event.created_at.isoformat() if event else None,
    })


@api_view(["POST"])
@module_required("sanitation")
def sanitation_establishment_enforcement_complied(request, establishment_id):
    """Body {"expected_previous_stage": "...", "note": "..."}."""
    serializer = SanitaryEnforcementComplianceSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    establishment, event = mark_enforcement_complied(
        establishment_id, request.user, **serializer.validated_data,
    )
    return Response({
        "id": establishment.pk,
        "enforcement_stage": establishment.enforcement_stage,
        "enforcement_stage_label": establishment.get_enforcement_stage_display(),
        "changed": True,
        "event_id": event.pk,
        "complied_at": event.created_at.isoformat(),
    })


def _tracking_no_store(view):
    """Cache-Control: no-store on every answer, including DRF's own 401/403/405."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response

    return wrapped


def _slip_payload(establishment, code):
    return {
        "tracking_code": code,
        "issued_at": (
            timezone.localtime(establishment.tracking_code_issued_at).isoformat()
            if establishment.tracking_code_issued_at else None
        ),
        "issued_by": staff_display_name(establishment.tracking_code_issued_by),
        "establishment": {
            "id": establishment.id,
            "business_name": establishment.business_name,
            "permit_number": establishment.permit_number,
            "business_type_name": establishment.business_type.name,
            "barangay": establishment.barangay,
        },
    }


def _tracking_log(request, establishment, what):
    # The label names the establishment only; never the code or its copy.
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_UPDATE,
        establishment,
        label=f"Owner's tracking code {what}: {establishment.business_name}"[:255],
        record_id=establishment.pk,
    )


def _not_configured(message):
    return Response({"detail": message}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


@_tracking_no_store
@api_view(["GET", "POST"])
@module_required("sanitation")
def sanitation_establishment_tracking_code(request, establishment_id):
    """The owner's private tracking code for the Owner's Slip.

    POST issues a new code (the old one stops working at once). The server
    keeps its hash, plus an encrypted copy when TRACKING_CODE_ENCRYPTION_KEY
    works, so GET can return the same code again for reprinting. GET answers
    409 no_reprintable_code when there is no usable copy (never issued, issued
    before SAN-25a or without the key): issue or reset the code instead.
    """
    if request.method == "GET":
        try:
            establishment = SanitaryEstablishment.objects.select_related(
                "business_type", "tracking_code_issued_by"
            ).get(pk=establishment_id)
        except SanitaryEstablishment.DoesNotExist:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            code = reprintable_tracking_code(establishment)
        except TrackingCodeNotConfigured:
            return _not_configured(NOT_CONFIGURED_MESSAGE)
        except TrackingCodeEncryptionNotConfigured:
            return _not_configured(ENCRYPTION_NOT_CONFIGURED_MESSAGE)
        except TrackingCodeUnreadable:
            return Response(
                {
                    "code": "encryption_key_mismatch",
                    "detail": (
                        "The stored tracking code cannot be read with the configured "
                        "TRACKING_CODE_ENCRYPTION_KEY. Check the key; reset the code only "
                        "if the key was lost."
                    ),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if code is None:
            return Response(
                {
                    "code": "no_reprintable_code",
                    "detail": (
                        "This establishment has no reprintable tracking code. "
                        "Reset the code to print a new Owner's Slip."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )
        _tracking_log(request, establishment, "viewed for printing")
        return Response(_slip_payload(establishment, code))

    try:
        establishment, code = issue_tracking_code(establishment_id, request.user)
    except SanitaryEstablishment.DoesNotExist:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    except TrackingCodeNotConfigured:
        return _not_configured(NOT_CONFIGURED_MESSAGE)

    _tracking_log(request, establishment, "issued")
    payload = _slip_payload(establishment, code)
    payload["issued_by"] = staff_display_name(request.user)
    # Additive: whether this code can be printed again later (GET).
    payload["reprintable"] = bool(establishment.tracking_code_encrypted)
    return Response(payload)


@_tracking_no_store
@api_view(["POST"])
@module_required("sanitation")
def sanitation_establishment_tracking_code_reset(request, establishment_id):
    """Explicit staff reset: a new permanent code replaces the old one, which
    stops working at once. Body {"confirm": true} (the JSON value true only).
    The new code is in this answer; afterwards GET reprints it."""
    if not isinstance(request.data, dict) or request.data.get("confirm") is not True:
        return Response(
            {"detail": "Confirm the reset by sending {\"confirm\": true}."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        establishment, code = issue_tracking_code(establishment_id, request.user, require_encryption=True)
    except SanitaryEstablishment.DoesNotExist:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    except TrackingCodeNotConfigured:
        return _not_configured(NOT_CONFIGURED_MESSAGE)
    except TrackingCodeEncryptionNotConfigured:
        return _not_configured(ENCRYPTION_NOT_CONFIGURED_MESSAGE)

    _tracking_log(request, establishment, "reset")
    payload = _slip_payload(establishment, code)
    payload["issued_by"] = staff_display_name(request.user)
    return Response(payload)


def staff_display_name(user):
    if user is None:
        return ""
    return user.get_full_name().strip() or user.username


INSPECTION_PHOTO_PAYLOAD_MESSAGE = (
    "With a photo, send the inspection as a JSON object in the \"payload\" field."
)


def inspection_sent_beside_photo(request):
    """The inspection of a multipart create: the same object a JSON create sends, as text in
    ``payload``, so a photo changes nothing about how the checklist and notes are read.
    None when it is missing or unreadable."""
    raw = request.data.get("payload")
    if not isinstance(raw, str):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@api_view(["GET", "POST"])
@module_required("sanitation")
@transaction.atomic
def sanitation_inspection_list(request):
    ensure_initial_sanitation_data()

    if request.method == "GET":
        inspections = SanitaryInspection.objects.select_related(
            "establishment",
            "establishment__business_type",
        ).prefetch_related("checklist_items")
        return Response(SanitaryInspectionSerializer(inspections, many=True).data)

    # One optional photo. request.data is not copied then: a large upload cannot be.
    upload = request.FILES.get("photo")
    stored_photo = None
    if upload is None:
        data = request.data.copy()
    else:
        data = inspection_sent_beside_photo(request)
        if data is None:
            return Response({"detail": INSPECTION_PHOTO_PAYLOAD_MESSAGE}, status=status.HTTP_400_BAD_REQUEST)
        try:
            # Stored before the inspection takes its locks: never upload while holding them.
            stored_photo, data["photo_documentation"] = store_image_file(upload, "inspections", strict=True)
        except UploadValidationError as error:
            return Response({"detail": error.message}, status=status.HTTP_400_BAD_REQUEST)
        except StorageServiceError as error:
            return Response({"detail": error.message}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    try:
        data["inspector_name"] = staff_display_name(request.user)
        serializer = SanitaryInspectionCreateSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        inspection = serializer.save()
        apply_default_next_due_date(inspection)
        sync_establishment_after_inspection(inspection, actor=request.user)
        log_activity(
            request,
            MODULE_SANITATION,
            ACTION_CREATE,
            inspection,
            label=str(inspection),
            record_id=inspection.pk,
        )
        if not inspection.is_draft:
            notify_event_safely("inspection_finalized", inspection, request.user)
    except Exception:
        # A refused inspection keeps no file.
        discard_stored_file(stored_photo)
        raise

    return Response(
        SanitaryInspectionSerializer(inspection).data,
        status=status.HTTP_201_CREATED,
    )


INSPECTION_FINALIZED_CODE = "inspection_finalized"
INSPECTION_FINALIZED_MESSAGE = (
    "This inspection is finalized and cannot be edited or deleted. "
    "Record a new inspection instead."
)


def requested_establishment_id(request):
    """The establishment a draft edit moves to, if valid; validation reports anything else."""
    data = request.data
    if not isinstance(data, dict) or not data.get("establishment"):
        return None
    field = SanitaryInspectionCreateSerializer().fields["establishment"]
    try:
        return field.to_internal_value(data["establishment"]).pk
    except serializers.ValidationError:
        return None


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@module_required("sanitation")
@transaction.atomic
def sanitation_inspection_detail(request, inspection_id):
    inspection = get_object_or_404(SanitaryInspection, pk=inspection_id)

    if request.method == "GET":
        return Response(SanitaryInspectionSerializer(inspection).data)

    new_establishment_id = None
    # A finalized inspection answers 409 whatever the body is, so only a draft's is read.
    if inspection.is_draft and request.method in ("PUT", "PATCH"):
        new_establishment_id = requested_establishment_id(request)
    # Judge finalization, and validate the snapshot, against the locked saved state.
    inspection = lock_inspection_for_write(inspection_id, new_establishment_id)
    if inspection is None:
        raise Http404("No SanitaryInspection matches the given query.")

    if not inspection.is_draft:
        return Response(
            {"code": INSPECTION_FINALIZED_CODE, "detail": INSPECTION_FINALIZED_MESSAGE},
            status=status.HTTP_409_CONFLICT,
        )

    if request.method != "DELETE":
        # A draft of an archived establishment is frozen until it is restored.
        ensure_not_archived(inspection.establishment)

    if request.method == "DELETE":
        inspection_label = str(inspection)
        inspection_id_value = inspection.pk
        inspection.delete()
        log_activity(
            request,
            MODULE_SANITATION,
            ACTION_DELETE,
            inspection,
            label=inspection_label,
            record_id=inspection_id_value,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = SanitaryInspectionCreateSerializer(
        inspection,
        data=request.data,
        partial=request.method == "PATCH",
    )
    # Ordinary edits retain the original author, including legacy stored names.
    serializer.fields["inspector_name"].read_only = True
    serializer.is_valid(raise_exception=True)
    inspection = serializer.save()
    apply_default_next_due_date(inspection)
    sync_establishment_after_inspection(inspection, actor=request.user)
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_UPDATE,
        inspection,
        label=str(inspection),
        record_id=inspection.pk,
    )
    if not inspection.is_draft:  # only drafts are edited, so this one was finalized now
        notify_event_safely("inspection_finalized", inspection, request.user)

    return Response(SanitaryInspectionSerializer(inspection).data)


@api_view(["GET"])
@module_required("sanitation")
def sanitation_permit_data(request):
    return Response(build_sanitation_permits_payload(request.query_params))


@api_view(["GET", "POST"])
@module_required("sanitation")
def sanitation_renewal_list(request):
    ensure_initial_sanitation_data()

    if request.method == "GET":
        return Response(build_sanitation_renewals_payload(request.query_params))

    data = request.data.copy()
    if not data.get("renewal_id"):
        data["renewal_id"] = generate_renewal_id()

    with transaction.atomic():
        serializer = SanitaryPermitRenewalSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        establishment = SanitaryEstablishment.objects.select_for_update().get(
            pk=serializer.validated_data["establishment"].pk)
        ensure_not_archived(establishment)
        # Checked under the establishment's lock, so two filings cannot both pass.
        permit_type = serializer.validated_data.get(
            "permit_type", SanitaryPermitRenewal._meta.get_field("permit_type").default)
        existing = open_renewal_for(establishment, permit_type)
        if existing is not None:
            return Response({
                "code": "renewal_already_open",
                "detail": (f"{establishment.business_name} already has an open {existing.permit_type.strip()} "
                           f"renewal ({existing.renewal_id}). Continue that one; a new renewal can be "
                           "filed after it is released."),
                "existing_renewal_id": existing.renewal_id,
                "existing_renewal": existing.pk,
            }, status=status.HTTP_409_CONFLICT)
        renewal = serializer.save()
        sync_renewal_progress(renewal, was_released=False)
        log_activity(
            request,
            MODULE_SANITATION,
            ACTION_CREATE,
            renewal,
            label=renewal.establishment.business_name,
            record_id=renewal.renewal_id,
        )
        if renewal.stage == RENEWAL_STAGE_RELEASED:
            notify_event_safely("permit_released", renewal, request.user)

    return Response(
        SanitaryPermitRenewalSerializer(renewal).data,
        status=status.HTTP_201_CREATED,
    )


# What may still be written on a Released renewal. None of it reaches the establishment's permit.
RELEASED_RENEWAL_EDITABLE = {"remarks", "inspection_status"}
RENEWAL_PAYMENT_ACTIONS = ("mark_paid", "mark_unpaid")


def released_renewal_refusal(detail):
    return Response({"code": "renewal_released_read_only", "detail": detail},
                    status=status.HTTP_409_CONFLICT)


def edit_released_renewal(renewal, data):
    """A Released renewal is permit history: its stage, checklist and permit details are closed.
    Remarks may only be added to, so nothing recorded is lost. Returns a refusal, or None."""
    keys = set(data.keys())
    if data.get("action") or not keys or keys - RELEASED_RENEWAL_EDITABLE:
        if not data.get("action"):
            # A malformed value is still reported as one (400), as on any renewal.
            SanitaryPermitRenewalSerializer(renewal, data=data, partial=True).is_valid(raise_exception=True)
        return released_renewal_refusal(
            "This renewal is already released and is kept as permit history. Its stage, "
            "checklist and permit details can no longer be changed.")
    remarks = data.get("remarks")
    if "remarks" in keys and not (isinstance(remarks, str) and remarks.startswith(renewal.remarks)
                                  and "\x00" not in remarks):
        return released_renewal_refusal(
            "Remarks of a released renewal can only be added to. Keep the recorded text and "
            "write after it.")
    if "inspection_status" in keys:
        serializer = SanitaryPermitRenewalSerializer(
            renewal, data={"inspection_status": data.get("inspection_status")}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
    if "remarks" in keys:
        # Saved as sent: the serializer would trim the text already recorded.
        renewal.remarks = remarks
        renewal.save(update_fields=["remarks", "updated_at"])
    return None


@api_view(["GET", "PATCH", "DELETE"])
@module_required("sanitation")
def sanitation_renewal_detail(request, renewal_id):
    renewal = get_object_or_404(SanitaryPermitRenewal, pk=renewal_id)

    if request.method == "GET":
        return Response(SanitaryPermitRenewalSerializer(renewal).data)

    if request.method == "DELETE":
        # Renewals are permit history and are never deleted.
        return Response({
            "code": "renewal_deletion_protected",
            "detail": "Permit renewals cannot be deleted; they are kept as permit history.",
        }, status=status.HTTP_409_CONFLICT)

    # Commit the PATCH's renewal/establishment writes and required audit together.
    with transaction.atomic():
        # Lock order: establishment, then renewal. A renewal of an archived
        # establishment is frozen until it is restored.
        establishment = SanitaryEstablishment.objects.select_for_update().get(pk=renewal.establishment_id)
        ensure_not_archived(establishment)
        renewal = SanitaryPermitRenewal.objects.select_for_update().select_related(
            "establishment", "establishment__business_type").get(pk=renewal.pk)
        was_released = renewal.stage == RENEWAL_STAGE_RELEASED
        action = request.data.get("action")
        if was_released and action not in RENEWAL_PAYMENT_ACTIONS:
            refusal = edit_released_renewal(renewal, request.data)
            if refusal is not None:
                return refusal
        elif action == "advance_stage":
            renewal = advance_renewal_stage(renewal)
        elif action == "mark_released":
            renewal.stage = "released"
            renewal = sync_renewal_progress(renewal, was_released=was_released)
        elif action == "mark_paid":
            renewal = mark_renewal_paid(
                renewal,
                payment_method=request.data.get("payment_method", ""),
                or_number=request.data.get("or_number", ""),
            )
        elif action == "mark_unpaid":
            renewal = mark_renewal_unpaid(renewal)
        elif action in ["resolve_overdue", "extend_validity"]:
            renewal = resolve_overdue_renewal(renewal)
        else:
            serializer = SanitaryPermitRenewalSerializer(
                renewal,
                data=request.data,
                partial=True,
            )
            serializer.is_valid(raise_exception=True)
            renewal = serializer.save()
            sync_renewal_progress(renewal, was_released=was_released)

        log_activity(
            request,
            MODULE_SANITATION,
            ACTION_UPDATE,
            renewal,
            label=renewal.establishment.business_name,
            record_id=renewal.renewal_id,
        )
        if renewal.stage == RENEWAL_STAGE_RELEASED and not was_released:
            notify_event_safely("permit_released", renewal, request.user)
        return Response(SanitaryPermitRenewalSerializer(renewal).data)


@api_view(["GET", "POST"])
@module_required("sanitation")
def sanitation_complaint_list(request):
    ensure_initial_sanitation_data()

    if request.method == "GET":
        return Response(build_sanitation_complaints_payload(request.query_params, request=request))

    data = request.data.copy()
    if not data.get("complaint_id"):
        data["complaint_id"] = generate_complaint_id()

    serializer = SanitaryComplaintSerializer(data=data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    complaint = serializer.save()
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_CREATE,
        complaint,
        label=complaint.category,
        record_id=complaint.complaint_id,
    )
    notify_event_safely("community_report_submitted", complaint, request.user)
    _notify_assignment(request, complaint, previous="")

    return Response(
        SanitaryComplaintSerializer(complaint, context={"request": request}).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH", "DELETE"])
@module_required("sanitation")
def sanitation_complaint_detail(request, complaint_id):
    complaint = get_object_or_404(SanitaryComplaint, pk=complaint_id)

    if request.method == "GET":
        return Response(SanitaryComplaintSerializer(complaint, context={"request": request}).data)

    if request.method == "DELETE":
        label = complaint.category
        record_id_value = complaint.complaint_id
        try:
            with transaction.atomic():
                complaint.delete()
        except PublicSubmissionDeletionProtected:
            return Response({"code": "public_submission_retained", "detail": RETENTION_MESSAGE}, status=409)
        log_activity(
            request,
            MODULE_SANITATION,
            ACTION_DELETE,
            complaint,
            label=label,
            record_id=record_id_value,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    data = request.data.copy()
    if data.get("status") == "resolved" and not data.get("resolved_date"):
        data["resolved_date"] = timezone.localdate().isoformat()
    previous_inspector = complaint.assigned_inspector

    serializer = SanitaryComplaintSerializer(
        complaint,
        data=data,
        partial=True,
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    complaint = serializer.save()
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_UPDATE,
        complaint,
        label=complaint.category,
        record_id=complaint.complaint_id,
    )
    _notify_assignment(request, complaint, previous=previous_inspector)
    return Response(SanitaryComplaintSerializer(complaint, context={"request": request}).data)


def _notify_assignment(request, complaint, previous):
    """Tell the assigned inspector (only them, never the actor) when a report gets an inspector or its
    inspector changes. The picker may send `assigned_inspector_id` (not stored) to settle a shared name."""
    current = (complaint.assigned_inspector or "").strip()
    if not current or current == (previous or "").strip():
        return
    data = request.data if hasattr(request.data, "get") else {}
    notify_event_safely("inspection_assigned", complaint, request.user,
                        inspector_id=data.get("assigned_inspector_id"))


@api_view(["GET"])
@module_required("sanitation")
def sanitation_submission_data(request):
    return Response(build_sanitation_submissions_payload(request.query_params))


@api_view(["GET"])
@module_required("sanitation")
def sanitation_report_data(request):
    return Response(build_sanitation_reports_payload(request.query_params))


def get_household_records_queryset(params=None):
    params = params or {}
    records = HouseholdSanitationRecord.objects.all()
    barangay = (params.get("barangay") or "").strip()
    status_filter = (params.get("status") or "").strip()
    search = (params.get("search") or "").strip()

    if barangay and barangay != "all":
        records = records.filter(barangay__iexact=barangay)

    if status_filter and status_filter != "all":
        records = records.filter(status=status_filter)

    if search:
        records = records.filter(
            Q(household_code__icontains=search)
            | Q(household_head__icontains=search)
            | Q(barangay__icontains=search)
            | Q(address__icontains=search)
            | Q(water_source__icontains=search)
            | Q(remarks__icontains=search)
        )

    return records


@api_view(["GET"])
@module_required("sanitation")
def household_barangay_list(request):
    ensure_initial_barangays()
    barangays = Barangay.objects.filter(is_active=True)
    return Response(BarangaySerializer(barangays, many=True).data)


@api_view(["GET"])
@module_required("sanitation")
def household_bootstrap_data(request):
    ensure_initial_household_data()

    records = get_household_records_queryset(request.query_params)
    barangays = Barangay.objects.filter(is_active=True)

    return Response(
        {
            "barangays": BarangaySerializer(barangays, many=True).data,
            "householdRecords": HouseholdSanitationRecordSerializer(
                records,
                many=True,
            ).data,
            "householdDashboardData": build_household_dashboard_payload(),
        }
    )


@api_view(["GET"])
@module_required("sanitation")
def household_dashboard_data(request):
    barangay = request.query_params.get("barangay")
    return Response(build_household_dashboard_payload(barangay=barangay))


@api_view(["GET", "POST"])
@module_required("sanitation")
def household_record_list(request):
    ensure_initial_household_data()

    if request.method == "GET":
        records = get_household_records_queryset(request.query_params)
        return Response(HouseholdSanitationRecordSerializer(records, many=True).data)

    data = request.data.copy()
    if not data.get("household_code"):
        from api.views.mobile import generate_household_code
        data["household_code"] = generate_household_code()

    serializer = HouseholdSanitationRecordSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    record = serializer.save()
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_CREATE,
        record,
        label=record.household_code,
        record_id=record.pk,
    )
    notify_event_safely("household_created", record, request.user)

    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@module_required("sanitation")
def household_record_detail(request, household_id):
    record = get_object_or_404(HouseholdSanitationRecord, pk=household_id)

    if request.method == "GET":
        return Response(HouseholdSanitationRecordSerializer(record).data)

    if request.method == "DELETE":
        record_label = record.household_code
        record_id_value = record.pk
        record.delete()
        log_activity(
            request,
            MODULE_SANITATION,
            ACTION_DELETE,
            record,
            label=record_label,
            record_id=record_id_value,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = HouseholdSanitationRecordSerializer(
        record,
        data=request.data,
        partial=request.method == "PATCH",
    )
    serializer.is_valid(raise_exception=True)
    record = serializer.save()
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_UPDATE,
        record,
        label=record.household_code,
        record_id=record.pk,
    )

    return Response(serializer.data)


@api_view(["GET"])
@module_required("sanitation")
def sanitation_inspector_list(request):
    """Names for the inspector pickers, and nothing else.

    Deliberately narrower than `sanitation_staff_list`: it returns only an id
    and a display name, so a dropdown never carries staff email addresses or
    account metadata. Inactive accounts are left out because they cannot carry
    out an inspection.
    """
    inspectors = (
        User.objects.filter(
            is_active=True,
            profile__role__in=[ROLE_SANITATION, ROLE_ADMIN],
        )
        .select_related("profile")
        .order_by("first_name", "last_name", "username")
    )

    return Response(
        [
            {"id": user.id, "name": user.get_full_name() or user.username}
            for user in inspectors
        ]
    )


def _no_store(response):
    # Account responses are never cached by browsers or proxies.
    response["Cache-Control"] = "no-store"
    return response


def _inspector_account_access_required(view):
    """Staff / Inspector Accounts access, by actor (see api.services.staff_accounts).

    Admins, heads and office managers may proceed (heads and managers are
    further limited by the views); an unclassified sanitation account keeps the
    read-only access the role always had; everyone else, including field
    accounts, is refused. Account authority never depends on is_staff."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        access = staff_access(request.user)
        if access in (ACCESS_ADMIN, ACCESS_HEAD, ACCESS_MANAGER) or (request.method == "GET" and access == ACCESS_READ_ONLY):
            request.staff_access = access
            return _no_store(view(request, *args, **kwargs))
        if request.method == "GET":
            detail = "You do not have access to this module."
        else:
            action = "create" if request.method == "POST" and "user_id" not in kwargs else "modify"
            detail = f"Administrator privileges are required to {action} inspector accounts."
        return _no_store(Response({"detail": detail}, status=status.HTTP_403_FORBIDDEN))

    return wrapped


# Keys a staff-account request may never carry: identity and privileges are not
# edited here, and passwords only through set-password.
_FORBIDDEN_ACCOUNT_KEYS = ("role", "is_superuser", "is_staff", "profile", "groups", "user_permissions", "resort")
_ACCOUNT_FIELD_NAMES = {"first_name": "first name", "last_name": "last name", "email": "email"}
_HEAD_KEY = "is_sanitation_head"


def _staff_payload(request, users, many=False):
    rows = users if many else [users]
    context = {"actor": request.user, "access": request.staff_access,
               "head_ids": head_group_member_ids(user.pk for user in rows)}
    return SanitaryStaffSerializer(users, many=many, context=context).data


def _account_label(user):
    return f"{user.get_full_name() or user.username} ({user.username})"


def _validated_account_type(request, value):
    """The account type a request may assign, or a 400 response."""
    if not isinstance(value, str) or value not in allowed_account_types(request.staff_access):
        return None, Response(
            {"detail": "This account type is not allowed.", "field": "sanitation_account_type"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return value, None


def _requested_head(request):
    """(present, value, error) for ``is_sanitation_head``. Only an admin may send it."""
    if _HEAD_KEY not in request.data:
        return False, None, None
    if request.staff_access != ACCESS_ADMIN:
        return True, None, Response(
            {"detail": "Only an administrator can make or remove a sanitation head.", "field": _HEAD_KEY},
            status=status.HTTP_403_FORBIDDEN,
        )
    value = request.data[_HEAD_KEY]
    if not isinstance(value, bool):
        return True, None, Response(
            {"detail": "is_sanitation_head must be true or false.", "field": _HEAD_KEY},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return True, value, None


_HEAD_NEEDS_OFFICE = "Only an active Sanitation Office account can be a sanitation head."


def _password_errors(password, user):
    try:
        validate_password(password, user=user)
    except DjangoValidationError as error:
        return " ".join(error.messages)
    return ""


def _not_manageable(request):
    if request.staff_access == ACCESS_HEAD:
        detail = "You can only manage office and field accounts, never a sanitation head or your own account."
    else:
        detail = "You can only manage field accounts other than your own."
    return Response({"detail": detail}, status=status.HTTP_403_FORBIDDEN)


def _managed_staff_or_error(request, user_id):
    """The sanitation account at ``user_id`` if this actor may manage it.

    Accounts outside the sanitation role are out of scope (404). Heads and
    office managers may manage only the accounts ``can_manage`` allows (403)."""
    staff_user = get_object_or_404(
        User.objects.select_related("profile"),
        pk=user_id,
        profile__role=ROLE_SANITATION,
    )
    if request.staff_access in (ACCESS_HEAD, ACCESS_MANAGER) and not can_manage(request.staff_access, request.user, staff_user):
        return staff_user, _not_manageable(request)
    return staff_user, None


def _locked_authority(request, target_id=None):
    """Inside a transaction: lock the actor's (and the target's) user rows, in id
    order, then re-decide on the CURRENT state. A demotion, reclassification or
    deactivation committed before this lock wins: the request is refused and
    nothing is written. Admin demotions take the same lock on the head's row."""
    ids = sorted({request.user.pk, *([target_id] if target_id else [])})
    list(User.objects.select_for_update().filter(pk__in=ids).order_by("pk").values_list("pk", flat=True))
    actor = User.objects.get(pk=request.user.pk)
    access = staff_access(actor) if actor.is_active else ACCESS_NONE
    if access != request.staff_access:
        return None, Response(
            {"detail": "Your account access changed. Reload the page and try again.", "code": "access_changed"},
            status=status.HTTP_403_FORBIDDEN,
        )
    if target_id is None:
        return None, None
    target = User.objects.select_related("profile").filter(pk=target_id, profile__role=ROLE_SANITATION).first()
    if target is None:
        raise Http404
    if access != ACCESS_ADMIN and not can_manage(access, actor, target):
        return None, _not_manageable(request)
    return target, None


@api_view(["GET"])
@_inspector_account_access_required
def sanitation_staff_access(request):
    """What the signed-in account may do on Staff / Inspector Accounts, so the
    page shows only the actions the server will accept."""
    types = allowed_account_types(request.staff_access)
    return Response({
        "access": request.staff_access,
        "can_create": request.staff_access in (ACCESS_ADMIN, ACCESS_HEAD, ACCESS_MANAGER),
        "is_head": request.staff_access == ACCESS_HEAD,
        "can_assign_head": request.staff_access == ACCESS_ADMIN,
        "account_types": [{"value": value, "label": ACCOUNT_TYPE_LABELS[value]} for value in types],
    })

@api_view(["GET", "POST"])
@_inspector_account_access_required
def sanitation_staff_list(request):
    if request.method == "GET":
        staff_users = User.objects.filter(profile__role=ROLE_SANITATION)
        if request.staff_access == ACCESS_MANAGER:
            staff_users = staff_users.filter(profile__sanitation_account_type__in=SANITATION_FIELD_ACCOUNT_TYPES)
        elif request.staff_access == ACCESS_HEAD:
            staff_users = staff_users.filter(profile__sanitation_account_type__in=(
                SANITATION_ACCOUNT_OFFICE, *SANITATION_FIELD_ACCOUNT_TYPES))
        staff_users = list(staff_users.select_related("profile").order_by("-date_joined"))
        return Response(_staff_payload(request, staff_users, many=True))

    # POST: Create a new Sanitary Inspector
    if any(key in request.data for key in _FORBIDDEN_ACCOUNT_KEYS):
        return Response(
            {"detail": "Role and privileges cannot be set here."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    head_present, make_head, head_error = _requested_head(request)
    if head_error:
        return head_error

    first_name = (request.data.get("first_name") or "").strip()
    last_name = (request.data.get("last_name") or "").strip()
    username = (request.data.get("username") or "").strip()
    password = request.data.get("password") or ""
    email = (request.data.get("email") or "").strip()

    if not first_name:
        return Response(
            {"detail": "First name is required.", "field": "first_name"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not last_name:
        return Response(
            {"detail": "Last name is required.", "field": "last_name"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not username:
        return Response(
            {"detail": "Username is required.", "field": "username"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not password:
        return Response(
            {"detail": "Password is required.", "field": "password"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Heads and office managers must choose a type (heads: office or field; managers: field).
    account_type = SANITATION_ACCOUNT_UNCLASSIFIED
    if "sanitation_account_type" in request.data or request.staff_access in (ACCESS_HEAD, ACCESS_MANAGER):
        account_type, error = _validated_account_type(request, request.data.get("sanitation_account_type"))
        if error:
            return error
    if make_head and account_type != SANITATION_ACCOUNT_OFFICE:
        return Response({"detail": _HEAD_NEEDS_OFFICE, "field": _HEAD_KEY}, status=status.HTTP_400_BAD_REQUEST)

    if User.objects.filter(username__iexact=username).exists():
        return Response(
            {"detail": f"Username '{username}' is already in use.", "field": "username"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if email and User.objects.filter(email__iexact=email).exists():
        return Response(
            {"detail": f"Email address '{email}' is already in use.", "field": "email"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    new_user = User(
        username=username,
        first_name=first_name,
        last_name=last_name,
        email=email,
        is_staff=False,
        is_active=True,
    )
    password_error = _password_errors(password, new_user)
    if password_error:
        return Response(
            {"detail": password_error, "field": "password"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    new_user.set_password(password)

    with transaction.atomic():
        _unused, authority_error = _locked_authority(request)
        if authority_error:
            return authority_error
        new_user.save()
        UserProfile.objects.update_or_create(
            user=new_user,
            defaults={"role": ROLE_SANITATION, "sanitation_account_type": account_type},
        )
        if make_head:
            add_head(new_user)

    # Audit entries are written after the save, outside its transaction, as before.
    log_activity(
        request,
        MODULE_SANITATION,
        ACTION_CREATE,
        new_user,
        label=shorten_label(_account_label(new_user)),
        record_id=new_user.pk,
    )
    if make_head:
        log_activity(request, MODULE_SANITATION, ACTION_UPDATE, new_user,
                     label=shorten_label(f"Made {_account_label(new_user)} a sanitation head"),
                     record_id=new_user.pk)

    new_user = User.objects.select_related("profile").get(pk=new_user.pk)
    notify_event_safely("staff_account_created", new_user, request.user)
    if make_head:
        notify_event_safely("staff_head_changed", new_user, request.user, made=True)
    return Response(_staff_payload(request, new_user), status=status.HTTP_201_CREATED)


def _requested_active(request):
    raw_active = request.data["is_active"]
    if isinstance(raw_active, str):
        return raw_active.strip().lower() in ("true", "1", "t", "yes")
    return bool(raw_active)


@api_view(["GET", "PATCH", "PUT"])
@_inspector_account_access_required
def sanitation_staff_detail(request, user_id):
    staff_user, error = _managed_staff_or_error(request, user_id)
    if error:
        return error

    if request.method == "GET":
        return Response(_staff_payload(request, staff_user))

    if "password" in request.data:
        return Response(
            {"detail": "Passwords are changed with set-password, not here.", "field": "password"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if "username" in request.data or any(key in request.data for key in _FORBIDDEN_ACCOUNT_KEYS):
        return Response(
            {"detail": "Username, role and privileges cannot be changed here."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    head_present, want_head, head_error = _requested_head(request)
    if head_error:
        return head_error

    new_type = None
    if "sanitation_account_type" in request.data:
        new_type, type_error = _validated_account_type(request, request.data["sanitation_account_type"])
        if type_error:
            return type_error

    # Prevent deactivating own account
    if "is_active" in request.data and not _requested_active(request) and staff_user.pk == request.user.pk:
        return Response(
            {"detail": "You cannot deactivate your own active account."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        staff_user, authority_error = _locked_authority(request, staff_user.pk)
        if authority_error:
            return authority_error

        was_active = staff_user.is_active
        if "is_active" in request.data:
            staff_user.is_active = _requested_active(request)

        before = {field: getattr(staff_user, field) for field in _ACCOUNT_FIELD_NAMES}

        if "first_name" in request.data:
            first_name = str(request.data["first_name"]).strip()
            if first_name:
                staff_user.first_name = first_name

        if "last_name" in request.data:
            last_name = str(request.data["last_name"]).strip()
            if last_name:
                staff_user.last_name = last_name

        if "email" in request.data:
            email = str(request.data["email"]).strip()
            if email and User.objects.filter(email__iexact=email).exclude(pk=staff_user.pk).exists():
                return Response(
                    {"detail": f"Email address '{email}' is already in use.", "field": "email"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            staff_user.email = email

        changed = [label for field, label in _ACCOUNT_FIELD_NAMES.items() if getattr(staff_user, field) != before[field]]
        profile = staff_user.profile
        type_changed = new_type is not None and new_type != profile.sanitation_account_type
        final_type = new_type if new_type is not None else profile.sanitation_account_type

        # Head = office AND the group. Leaving office or being deactivated ends it in
        # this same transaction; a stale membership on a non-head is dropped too.
        was_member = in_head_group(staff_user.pk)
        was_head = was_member and profile.sanitation_account_type == SANITATION_ACCOUNT_OFFICE
        head_after = want_head if head_present else was_head
        if head_present and want_head and (final_type != SANITATION_ACCOUNT_OFFICE or not staff_user.is_active):
            return Response({"detail": _HEAD_NEEDS_OFFICE, "field": _HEAD_KEY}, status=status.HTTP_400_BAD_REQUEST)
        head_after = bool(head_after and final_type == SANITATION_ACCOUNT_OFFICE and staff_user.is_active)

        staff_user.save()
        if type_changed:
            profile.sanitation_account_type = new_type
            profile.save(update_fields=["sanitation_account_type"])
        if was_member and not head_after:
            remove_head(staff_user)
        elif head_after and not was_member:
            add_head(staff_user)

    # Field edits name the fields that changed (never their values); a pure
    # activation change keeps its long-standing label.
    if changed:
        label = f"Updated {_account_label(staff_user)}: {', '.join(changed)}"
    elif (type_changed or head_present) and "is_active" not in request.data:
        label = None
    else:
        label = f"{_account_label(staff_user)} - {'Activated' if staff_user.is_active else 'Deactivated'}"
    if label:
        log_activity(request, MODULE_SANITATION, ACTION_UPDATE, staff_user,
                     label=shorten_label(label), record_id=staff_user.pk)
    if type_changed:
        log_activity(
            request, MODULE_SANITATION, ACTION_UPDATE, staff_user,
            label=shorten_label(f"Classified {_account_label(staff_user)} as {ACCOUNT_TYPE_LABELS[new_type]}"),
            record_id=staff_user.pk,
        )
    if was_head != head_after:
        words = "a sanitation head" if head_after else "as sanitation head"
        verb = "Made" if head_after else "Removed"
        log_activity(request, MODULE_SANITATION, ACTION_UPDATE, staff_user,
                     label=shorten_label(f"{verb} {_account_label(staff_user)} {words}"),
                     record_id=staff_user.pk)

    staff_user = User.objects.select_related("profile").get(pk=staff_user.pk)
    if type_changed:
        notify_event_safely("staff_account_type_changed", staff_user, request.user)
    if was_head != head_after:
        notify_event_safely("staff_head_changed", staff_user, request.user, made=head_after)
    if was_active and not staff_user.is_active:
        notify_event_safely("staff_account_deactivated", staff_user, request.user)
    return Response(_staff_payload(request, staff_user))


@api_view(["POST"])
@_inspector_account_access_required
def sanitation_staff_set_password(request, user_id):
    """Set a new password for an account this actor manages.

    The actor re-enters their own password. Django's configured validators run
    against the target. Saving the new password revokes the target's token
    (SEC-NEW-4), so they must sign in again on web and phone. No password is
    ever returned or logged. Authority is checked again under the row locks
    just before the write."""
    staff_user, error = _managed_staff_or_error(request, user_id)
    if error:
        return error

    values = {}
    for field in ("new_password", "confirm_password", "current_password"):
        value = request.data.get(field)
        if not isinstance(value, str) or not value:
            return Response({"detail": "This field is required.", "field": field}, status=status.HTTP_400_BAD_REQUEST)
        values[field] = value

    # Re-authentication is rate-limited per ACTOR in the login admission table
    # (5 wrong attempts per 15 minutes). At the limit the password is not checked.
    try:
        reservation = login_admission.reserve_reauth(request.user.pk)
    except login_admission.ReauthThrottled as throttled:
        response = Response(
            {"detail": throttled.detail, "code": "reauthentication_throttled", "retry_after": throttled.wait},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
        response["Retry-After"] = str(throttled.wait)
        return response
    except login_admission.ReauthUnavailable as unavailable:
        return Response({"detail": unavailable.detail, "code": unavailable.default_code},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE)

    correct = request.user.check_password(values["current_password"])
    try:
        login_admission.finalize_reauth(reservation, correct)
    except login_admission.ReauthUnavailable as unavailable:
        return Response({"detail": unavailable.detail, "code": unavailable.default_code},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if not correct:
        log_activity(
            request, MODULE_SANITATION, ACTION_UPDATE, staff_user,
            label=shorten_label(f"Failed password reset for {_account_label(staff_user)}: incorrect current password"),
            record_id=staff_user.pk,
        )
        return Response(
            {"detail": "Your password is incorrect.", "field": "current_password", "code": "reauthentication_failed"},
            status=status.HTTP_403_FORBIDDEN,
        )
    if values["new_password"] != values["confirm_password"]:
        return Response(
            {"detail": "The two new passwords do not match.", "field": "confirm_password"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        staff_user, authority_error = _locked_authority(request, staff_user.pk)
        if authority_error:
            return authority_error
        password_error = _password_errors(values["new_password"], staff_user)
        if password_error:
            return Response({"detail": password_error, "field": "new_password"}, status=status.HTTP_400_BAD_REQUEST)

        staff_user.set_password(values["new_password"])
        staff_user.save()

    log_activity(
        request, MODULE_SANITATION, ACTION_UPDATE, staff_user,
        label=shorten_label(f"Password reset for {_account_label(staff_user)}"),
        record_id=staff_user.pk,
    )
    notify_event_safely("staff_password_reset", staff_user, request.user)
    return Response({
        "detail": "Password updated. The account must sign in again on every device.",
        "account": _staff_payload(request, staff_user),
    })
