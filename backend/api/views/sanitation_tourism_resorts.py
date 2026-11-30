"""Sanitation's view of resorts registered in the Tourism System, and the explicit staff link.

Phase 1: read-only list. Phase 3: link/unlink one Tourism resort to one existing
Sanitation establishment, only by an explicit, confirmed staff action. Nothing here
matches by name, creates establishments, or touches permits, compliance, inspections,
renewals or any business field. Tourism registration is not a sanitary permit and
says nothing about sanitation compliance.
"""
from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError, OperationalError, connection, transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from api.models import ACTION_UPDATE, MODULE_SANITATION, Resort, SanitaryEstablishment
from api.permissions import module_required
from api.services.activity import log_activity, shorten_label
from api.services.establishment_archive import archived_response_body


def visible_resorts():
    # Import-made placeholders and the fallback bucket are not real resorts.
    return Resort.objects.filter(is_placeholder=False, is_fallback=False)


def linked_summary(establishment):
    """The only Sanitation data shown next to a resort, read from the establishment itself."""
    if establishment is None:
        return None
    return {
        "id": establishment.pk,
        "business_name": establishment.business_name,
        "compliance_status": establishment.compliance_status,
        "permit_status": establishment.permit_status,
        "linked_at": serializers.DateTimeField().to_representation(establishment.tourism_linked_at),
        # Additive: an existing link to an archived establishment is kept and shown with a badge.
        "is_archived": establishment.is_archived,
    }


class SanitationTourismResortSerializer(serializers.ModelSerializer):
    """Explicit allowlist. Never add owner account, photos, ratings, arrivals,
    itinerary, the Mayor's-permit flag or anything from tourist records."""

    sanitation_establishment = serializers.SerializerMethodField()

    class Meta:
        model = Resort
        fields = ["resort_id", "resort_name", "type", "location", "is_active", "sanitation_establishment"]
        read_only_fields = fields

    def get_sanitation_establishment(self, resort):
        try:
            return linked_summary(resort.sanitation_establishment)
        except ObjectDoesNotExist:
            return None


RESORT_FIELDS = ["resort_id", "resort_name", "type", "location", "is_active"]
SUMMARY_FIELDS = [f"sanitation_establishment__{name}" for name in (
    "id", "business_name", "compliance_status", "permit_status", "tourism_linked_at", "tourism_resort",
    "is_archived",
)]


@api_view(["GET"])
@module_required("sanitation")
def sanitation_tourism_resort_list(request):
    # No reference seeding is triggered here: the Tourism seeder can add/delete resorts.
    resorts = visible_resorts()
    if request.query_params.get("include_inactive", "").strip().lower() != "true":
        resorts = resorts.filter(is_active=True)
    resorts = (resorts.select_related("sanitation_establishment")
               .only(*RESORT_FIELDS, *SUMMARY_FIELDS)
               .order_by("resort_name", "resort_id"))
    return Response(SanitationTourismResortSerializer(resorts, many=True).data)


# ---------------------------------------------------------------------------
# Explicit link / unlink (Phase 3)
# ---------------------------------------------------------------------------

class LiteralTrueField(serializers.Field):
    """Accepts only the JSON value true (not "true", 1 or "yes")."""

    default_error_messages = {"invalid": 'Confirmation required: send "confirm": true.'}

    def to_internal_value(self, data):
        if data is not True:
            self.fail("invalid")
        return True

    def to_representation(self, value):
        return value


class ConfirmSerializer(serializers.Serializer):
    confirm = LiteralTrueField(error_messages={"required": 'Confirmation required: send "confirm": true.'})


class LinkSerializer(ConfirmSerializer):
    establishment_id = serializers.IntegerField(min_value=1)


class LinkConflict(Exception):
    def __init__(self, code, detail, **extra):
        super().__init__(detail)
        self.body = {"code": code, "detail": detail, **extra}


RESORT_TAKEN = "This Tourism resort is already linked to another Sanitation establishment. Unlink it first."
ESTABLISHMENT_TAKEN = "This Sanitation establishment is already linked to another Tourism resort. Unlink it first."
SAME_PAIR = "This Tourism resort is already linked to this Sanitation establishment."
NOT_LINKED = "This Tourism resort is not linked to a Sanitation establishment."
BUSY = "Another change to this link is in progress. Reload and try again."


def link_conflict(resort, establishment):
    """Pre-check on locked rows. The conditional update and the database unique
    constraint below remain the backstop if this is ever bypassed."""
    if establishment.tourism_resort_id == resort.pk:
        return LinkConflict("already_linked", SAME_PAIR)
    holder = (SanitaryEstablishment.objects.filter(tourism_resort=resort).exclude(pk=establishment.pk)
              .only("id", "business_name").first())
    if holder is not None:
        return LinkConflict("resort_already_linked", RESORT_TAKEN,
                            establishment={"id": holder.pk, "business_name": holder.business_name})
    if establishment.tourism_resort_id is not None:
        other = Resort.objects.only("resort_id", "resort_name").get(pk=establishment.tourism_resort_id)
        return LinkConflict("establishment_already_linked", ESTABLISHMENT_TAKEN,
                            resort={"resort_id": other.pk, "resort_name": other.resort_name})
    return None


def not_found():
    return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)


def conflict_response(body):
    return Response(body, status=status.HTTP_409_CONFLICT)


def busy_or_raise(error):
    # PostgreSQL serializes on the row locks; SQLite may instead reject a
    # competing writer with "database is locked" (same handling as enforcement).
    if connection.vendor == "sqlite" and "locked" in str(error).lower():
        return conflict_response({"code": "busy", "detail": BUSY})
    raise error


def link_label(verb, resort, establishment):
    return shorten_label(
        f"Tourism resort {verb}: resort #{resort.pk} ({shorten_label(resort.resort_name, 80)}) "
        f"- establishment #{establishment.pk} ({shorten_label(establishment.business_name, 80)})"
    )


@api_view(["POST"])
@module_required("sanitation")
def sanitation_tourism_resort_link(request, resort_id):
    serializer = LinkSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    establishment_id = serializer.validated_data["establishment_id"]
    try:
        with transaction.atomic():
            # Lock order everywhere: resort, then establishment.
            resort = visible_resorts().select_for_update().filter(pk=resort_id).first()
            if resort is None:
                return not_found()
            establishment = (SanitaryEstablishment.objects.select_for_update()
                             .filter(pk=establishment_id).first())
            if establishment is None:
                return not_found()
            if establishment.is_archived:
                # A closed (archived) establishment is never newly linked; Unlink still works.
                return conflict_response(archived_response_body())
            conflict = link_conflict(resort, establishment)
            if conflict is not None:
                return conflict_response(conflict.body)
            linked_at = timezone.now()
            # Restricted update: no save() override, no auto_now updated_at, no
            # permit/compliance logic. Conditional on the establishment being free.
            changed = SanitaryEstablishment.objects.filter(
                pk=establishment.pk, tourism_resort__isnull=True,
            ).update(tourism_resort=resort, tourism_linked_by=request.user, tourism_linked_at=linked_at)
            if changed != 1:
                raise LinkConflict("establishment_already_linked", ESTABLISHMENT_TAKEN)
            establishment.tourism_resort_id = resort.pk
            establishment.tourism_linked_at = linked_at
            log_activity(request, MODULE_SANITATION, ACTION_UPDATE, establishment,
                         label=link_label("linked", resort, establishment), record_id=establishment.pk)
    except LinkConflict as error:
        return conflict_response(error.body)
    except IntegrityError:
        # The one-to-one unique constraint: another establishment took this resort.
        return conflict_response({"code": "resort_already_linked", "detail": RESORT_TAKEN})
    except OperationalError as error:
        return busy_or_raise(error)
    return Response({"resort_id": resort.pk, "sanitation_establishment": linked_summary(establishment)})


@api_view(["POST"])
@module_required("sanitation")
def sanitation_tourism_resort_unlink(request, resort_id):
    ConfirmSerializer(data=request.data).is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            resort = visible_resorts().select_for_update().filter(pk=resort_id).first()
            if resort is None:
                return not_found()
            establishment = (SanitaryEstablishment.objects.select_for_update()
                             .filter(tourism_resort=resort).first())
            if establishment is None:
                return conflict_response({"code": "not_linked", "detail": NOT_LINKED})
            # All three cleared together (check constraint san_est_tourism_link_provenance).
            changed = SanitaryEstablishment.objects.filter(pk=establishment.pk, tourism_resort=resort).update(
                tourism_resort=None, tourism_linked_by=None, tourism_linked_at=None,
            )
            if changed != 1:
                raise LinkConflict("not_linked", NOT_LINKED)
            log_activity(request, MODULE_SANITATION, ACTION_UPDATE, establishment,
                         label=link_label("unlinked", resort, establishment), record_id=establishment.pk)
    except LinkConflict as error:
        return conflict_response(error.body)
    except OperationalError as error:
        return busy_or_raise(error)
    return Response({"resort_id": resort.pk, "sanitation_establishment": None})


# ---------------------------------------------------------------------------
# Establishment candidates for the link picker (Phase 4a search, Phase 4b-3a browse)
# ---------------------------------------------------------------------------

# The Sanitation business types that represent resorts. In search mode it only
# flags a result for the picker's soft warning; in browse mode it selects which
# business types are listed. It never ranks results.
RESORT_BUSINESS_TYPE_NAMES = frozenset({"Resort / Picnic Ground", "Pool / Resort"})
CANDIDATE_QUERY_MIN = 2
CANDIDATE_LIMIT_DEFAULT = 20
CANDIDATE_LIMIT_MAX = 50


class EstablishmentCandidateSerializer(serializers.ModelSerializer):
    """Explicit allowlist. Never owner name, contact, address, coordinates,
    account, tracking code, photos, inspections or renewals."""

    business_type = serializers.CharField(source="business_type.name", read_only=True)
    is_resort_type = serializers.SerializerMethodField()
    linked_resort = serializers.SerializerMethodField()

    class Meta:
        model = SanitaryEstablishment
        fields = ["id", "business_name", "business_type", "barangay", "permit_number", "permit_status",
                  "compliance_status", "is_resort_type", "linked_resort"]
        read_only_fields = fields

    def get_is_resort_type(self, establishment):
        return establishment.business_type.name in RESORT_BUSINESS_TYPE_NAMES

    def get_linked_resort(self, establishment):
        resort = establishment.tourism_resort
        return None if resort is None else {"resort_id": resort.pk, "resort_name": resort.resort_name}


class CandidateQuerySerializer(serializers.Serializer):
    # Only these three parameters are read; anything else (e.g. a resort id or
    # name) is ignored, so neither mode can ever be driven by a resort.
    q = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, default="")
    limit = serializers.IntegerField(required=False, min_value=1)
    offset = serializers.IntegerField(required=False, min_value=0)

    def validate_q(self, value):
        # Blank means browse mode; 1 character is neither browse nor a usable search.
        if 0 < len(value) < CANDIDATE_QUERY_MIN:
            raise serializers.ValidationError(f"Type at least {CANDIDATE_QUERY_MIN} characters to search.")
        return value


@api_view(["GET"])
@module_required("sanitation")
def sanitation_tourism_establishment_candidates(request):
    """Establishments the link picker may offer. The response is always a bare list.

    - Search mode (q of 2+ characters after trimming): plain case-insensitive
      "contains" on business name or permit number, every business type, linked
      establishments included (with linked_resort); ordered by business name, then id.
    - Browse mode (q absent, empty or whitespace only): only resort-type
      establishments (RESORT_BUSINESS_TYPE_NAMES) that are not linked to any
      Tourism resort; ordered alphabetically, case-insensitive, then id.
    - q of 1 character: 400.
    Neither mode ranks, scores or matches by similarity, and neither reads a
    resort id or name. limit: default 20, at most 50. offset: default 0.

    Paging convention: the client asks for limit = page_size + 1 and shows
    page_size rows; receiving page_size + 1 rows means another page exists.
    """
    params = CandidateQuerySerializer(data={
        key: request.query_params[key] for key in ("q", "limit", "offset") if key in request.query_params
    })
    params.is_valid(raise_exception=True)
    text = params.validated_data["q"]
    limit = min(params.validated_data.get("limit", CANDIDATE_LIMIT_DEFAULT), CANDIDATE_LIMIT_MAX)
    offset = params.validated_data.get("offset", 0)
    # Archived (closed) establishments are never offered for a new link.
    candidates = SanitaryEstablishment.objects.filter(is_archived=False)
    if text:
        # Plain case-insensitive "contains" on business name and permit number only:
        # no ranking, no similarity, no automatic matching.
        candidates = (candidates.filter(Q(business_name__icontains=text) | Q(permit_number__icontains=text))
                      .order_by("business_name", "id"))
    else:
        candidates = (candidates.filter(business_type__name__in=RESORT_BUSINESS_TYPE_NAMES,
                                        tourism_resort__isnull=True)
                      .order_by(Lower("business_name"), "id"))
    candidates = (candidates
                  .select_related("business_type", "tourism_resort")
                  .only("id", "business_name", "barangay", "permit_number", "permit_status", "compliance_status",
                        "business_type__name", "tourism_resort__resort_id", "tourism_resort__resort_name")
                  [offset:offset + limit])
    return Response(EstablishmentCandidateSerializer(candidates, many=True).data)
