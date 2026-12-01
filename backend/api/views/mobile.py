import json
import logging
import math
import re

from api.location_serializers import sanitation_location_details
from datetime import timedelta
from functools import wraps
from urllib.parse import parse_qs, unquote, urlparse

from django.conf import settings
from django.http import QueryDict
from django.core.files.uploadedfile import UploadedFile
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from django.core.exceptions import ObjectDoesNotExist
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from api.models import (
    ACTION_CREATE,
    ACTION_UPDATE,
    BOOKING_STATUS_ARRIVED,
    COMPLAINT_STATUS_PENDING,
    COMPLAINT_STATUS_REJECTED,
    COMPLAINT_STATUS_RESOLVED,
    MODULE_SANITATION,
    MODULE_TOURISM,
    NOTIFICATION_AUDIENCE_PUBLIC,
    NOTIFICATION_MODULE_GENERAL,
    NOTIFICATION_MODULE_SANITATION,
    NOTIFICATION_MODULE_TOURISM,
    NOTIFICATION_TYPE_PUBLIC_ADVISORY,
    Barangay,
    BoatType,
    Country,
    EmergencyContact,
    FeedbackEntry,
    HouseholdSanitationRecord,
    Itinerary,
    Notification,
    Province,
    Region,
    Resort,
    SanitaryBusinessType,
    SanitaryComplaint,
    SanitaryEstablishment,
    SanitaryInspection,
    TouristRecord,
    TravelMode,
    VisitPurpose,
    country_requires_location,
)
from api.seeders import (
    ensure_initial_barangays,
    ensure_initial_household_data,
    ensure_initial_reference_data,
    ensure_initial_sanitation_data,
    generate_survey_id,
)
from api.serializers import (
    BarangaySerializer,
    PublicEmergencyContactSerializer,
    PublicSanitaryComplaintSubmissionSerializer,
    FeedbackEntrySerializer,
    HouseholdSanitationRecordSerializer,
    ResortSerializer,
    SanitaryBusinessTypeSerializer,
    SanitaryComplaintSerializer,
    SanitaryInspectionCreateSerializer,
    SanitaryInspectionSerializer,
    TouristRecordSerializer,
)
from api.permissions import module_required
from api.services.tracking_codes import (
    NOT_CONFIGURED_MESSAGE,
    TrackingCodeNotConfigured,
    find_establishment_by_code,
    owner_status_payload,
)
from api.throttles import (
    FeedbackReplyRateThrottle,
    OwnerStatusRateThrottle,
    PassStatusRateThrottle,
    ReviewVisitRateThrottle,
    CommunityReportContactRateThrottle,
    CommunityReportIpRateThrottle,
)
from api.services.public_reporting import (
    matching_submission, public_receipt, record_submission, submission_fingerprint,
)
from api.services.activity import log_activity
from api.services.establishment_archive import PERMIT_VERIFY_CLOSED_MESSAGE, ensure_not_archived
from api.services.notifications import (
    notify_event_safely, notify_new_feedback, notify_new_tourist_record, notify_safely,
)
from api.services.inspection_rules import check_against_current, reject_future_date
from api.services.requirements import ensure_requirements_configured
from api.services.sanitation import (
    COMMUNITY_REPORT_CATEGORY_PRIORITIES,
    community_report_category,
    generate_complaint_id,
    apply_default_next_due_date,
    sync_establishment_after_inspection,
    with_establishment_rollups,
)
from api.services.mobile_content import build_app_content
from api.services.destination_figures import annotate_destination_figures
from api.services.tourism import build_reference_tables_payload, read_tourism_theme
from api.services.upload import (
    StorageServiceError,
    UploadValidationError,
    save_image_file,
    validate_image_file,
)

logger = logging.getLogger(__name__)

# The mobile feedback screen allows at most this many photos per review.
MAX_FEEDBACK_PHOTOS = 5


from django.core.cache import cache

MOBILE_ACTIVE_BARANGAYS_CACHE_KEY = "mobile_active_barangays_v1"
MOBILE_ACTIVE_BARANGAYS_CACHE_TIMEOUT = 900  # 15 minutes


def get_cached_active_barangays():
    data = cache.get(MOBILE_ACTIVE_BARANGAYS_CACHE_KEY)
    if data is None:
        data = BarangaySerializer(
            Barangay.objects.filter(is_active=True),
            many=True,
        ).data
        cache.set(
            MOBILE_ACTIVE_BARANGAYS_CACHE_KEY,
            data,
            timeout=MOBILE_ACTIVE_BARANGAYS_CACHE_TIMEOUT,
        )
    return data


def _app_content_or_nothing():
    """{"appContent": ...}, or {} if building it fails for a reason nobody foresaw. The app is only told about
    its texts here; every other key of the bootstrap, which every installed app depends on, must not be lost
    because of them. The app then shows the texts it has written in its own code. The failure is logged at ERROR
    with the word APPCONTENT_FAILED."""
    try:
        return {"appContent": build_app_content()}
    except Exception:
        # ERROR level and a fixed word to search for in the Render logs: this is a SILENT failure path on purpose (the
        # bootstrap still answers 200), so the log and the "is appContent there" check on live are the only ways to see it.
        logger.error("APPCONTENT_FAILED: appContent could not be built, so the bootstrap is sent without it", exc_info=True)
        return {}


FEATURED_LIMIT = 6
HIDDEN_GEMS_LIMIT = 6


def select_featured(destinations):
    """The "Most Popular" of the app: the six destinations with the most people who ARRIVED in the last 365 days.

    `destinations` are already filtered (active, not excluded) and carry the annotated figures. Order: rolling_total most first, then the
    better rating, then the newest resort_id (the primary key: nothing ties after it). A sliding 365 days, not the month (which starts again
    at 0 for everybody) and not the calendar year (which does on 1 January). monthly_arrivals (the column) is NOT used: it is seeded demo
    data, repeated from id 7 on.
    """
    ranked = sorted(
        destinations,
        key=lambda r: (-(getattr(r, "rolling_total", 0) or 0), -(r.tourism_rating or 0.0), -r.resort_id),
    )
    return ranked[:FEATURED_LIMIT]


def select_hidden_gems(destinations, featured):
    """The "Hidden Gems" of the app: the destinations that are not featured, the least visited first.

    `destinations` are already filtered (active, not excluded) and carry the annotated figures. A featured one is never here, so no resort
    is in both lists. Order: people who ARRIVED in the last 365 days (rolling_total) fewest first, then visible reviews (review_total)
    fewest first, then the newest resort_id first (the primary key: nothing ties after it). The sliding 365 days, as for the featured list.
    monthly_arrivals (the column) is NOT used: it is seeded demo data, repeated from id 7 on.
    """
    featured_ids = {r.resort_id for r in featured}
    rest = [r for r in destinations if r.resort_id not in featured_ids]
    rest.sort(
        key=lambda r: (
            getattr(r, "rolling_total", 0) or 0,
            getattr(r, "review_total", 0) or 0,
            -r.resort_id,
        )
    )
    return rest[:HIDDEN_GEMS_LIMIT]


@api_view(["GET"])
@permission_classes([AllowAny])
def mobile_tourism_bootstrap(request):
    ensure_mobile_reference_data(include_barangays=True)

    all_resorts = list(annotate_destination_figures(Resort.objects.all()))

    filtered_destinations = [
        r for r in all_resorts
        if r.is_active
        and r.resort_name not in MOBILE_EXCLUDED_DESTINATION_NAMES
        and "kwebang" not in (r.resort_name or "").lower()
    ]
    filtered_destinations.sort(
        key=lambda r: (
            -(getattr(r, "visitor_total", 0) or 0),
            -(r.monthly_arrivals or 0),
            -(r.tourism_rating or 0.0),
            r.resort_name or "",
        )
    )
    # Every destination that is not excluded above reaches the app (it was cut at 10 before); the featured list is still its first six.
    destinations = filtered_destinations
    # Only the two lists of the home page follow the year. `destinations` keeps its order.
    featured_destinations = select_featured(destinations)
    hidden_gems = select_hidden_gems(destinations, featured_destinations)

    return Response(
        {
            "referenceTables": build_reference_tables_payload(
                resorts=[r for r in all_resorts if r.is_active], active_only=True, request=request
            ),
            "destinations": ResortSerializer(destinations, many=True, context={"request": request}).data,
            "featuredDestinations": ResortSerializer(featured_destinations, many=True, context={"request": request}).data,
            # Destinations the featured list does not show, the least visited first (see select_hidden_gems).
            "hiddenGems": ResortSerializer(hidden_gems, many=True, context={"request": request}).data,
            "barangays": get_cached_active_barangays(),
            "notifications": build_mobile_notifications(),
            "theme": read_tourism_theme(),
            # Active contacts, in order. A NEW key: the app already installed
            # reads only the keys it knows (MobileBootstrap.fromJson) and
            # ignores this one.
            "emergencyContacts": PublicEmergencyContactSerializer(
                EmergencyContact.objects.filter(is_active=True), many=True
            ).data,
            # The texts of Mobile App Content, with the fee placeholders filled in. The LAST key, so the bytes
            # before it are exactly what they were. An app already installed ignores it.
            **_app_content_or_nothing(),
        }
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def mobile_destination_list(request):
    ensure_mobile_reference_data()

    destinations = get_mobile_destination_queryset()
    search = request.query_params.get("search", "").strip()
    destination_type = request.query_params.get("type", "").strip()

    if search:
        destinations = destinations.filter(
            Q(resort_name__icontains=search)
            | Q(location__icontains=search)
            | Q(short_description__icontains=search)
            | Q(type__icontains=search)
        )

    if destination_type:
        destinations = destinations.filter(type__iexact=destination_type)

    if not search and not destination_type:
        destinations = get_mobile_top_destinations()

    return Response(ResortSerializer(destinations, many=True, context={"request": request}).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def mobile_destination_detail(request, resort_id):
    ensure_mobile_reference_data()
    resort = get_object_or_404(
        get_mobile_destination_queryset(),
        resort_id=resort_id,
    )
    # The hidden ones are filtered out BEFORE the slice of five. Filtering after
    # it would let a hidden review take one of the five places and the app
    # would show fewer than it has.
    feedback = FeedbackEntry.objects.filter(
        destination=resort, is_hidden=False
    ).order_by("-date", "-id")[:5]

    # Public: only what PublicFeedbackSerializer lists, and the byline is the
    # reviewer's initials. Staff see the typed name through /api/feedback/,
    # which needs a login.
    recent_feedback = PublicFeedbackSerializer(feedback, many=True).data

    return Response(
        {
            "destination": ResortSerializer(resort, context={"request": request}).data,
            "recentFeedback": recent_feedback,
        }
    )


ANONYMOUS_REVIEWER = "Mobile Tourist"


def public_reviewer_initials(name):
    """A public review's byline: "Juan Dela Cruz" -> "J.D.C.".

    The first letter of each word, uppercase, dot-separated. A name with no
    letters, and the app's own anonymous default, stay "Mobile Tourist".
    """
    name = (name or "").strip()
    if name == ANONYMOUS_REVIEWER:
        return ANONYMOUS_REVIEWER
    initials = [
        next((char for char in word if char.isalpha()), "").upper()
        for word in name.split()
    ]
    initials = [initial for initial in initials if initial]
    return "".join(f"{initial}." for initial in initials) or ANONYMOUS_REVIEWER


class PublicFeedbackSerializer(serializers.ModelSerializer):
    """A review as the PUBLIC may see it (the public destination detail).

    An explicit list, on purpose, and not "everything the staff serializer
    has": a field added to the model or to FeedbackEntrySerializer later does
    NOT reach the public unless somebody adds it here, and then the test of
    the exact set of keys fails until they say so. Each field is here because
    the app shows it:

      id        the app's reference for the review
      reviewer  the INITIALS (public_reviewer_initials), never the typed name
      rating    the stars
      date      the date shown under the byline
      message   the comment (it has the cleanliness rating added to its end)
      photos    the photo addresses
      reply     the tourism office's reply

    Not public: destinationId (the request is for one destination), status
    (a sentiment, which the app does not show) and title (the same text for
    every review sent from the app).
    """

    reviewer = serializers.SerializerMethodField()

    class Meta:
        model = FeedbackEntry
        fields = ["id", "reviewer", "rating", "date", "message", "photos", "reply"]
        read_only_fields = fields

    def get_reviewer(self, obj):
        return public_reviewer_initials(obj.reviewer)


MOBILE_EXCLUDED_DESTINATION_NAMES = {
    "",
    ".",
    "+",
    "0.0",
    "A",
    "Day tour",
    "No resort",
    "Private Property",
    "Residence",
    "Transient",
    "Others / Private Residence",
}


def get_mobile_destination_queryset():
    return annotate_destination_figures(
        Resort.objects.filter(is_active=True).exclude(
            resort_name__in=MOBILE_EXCLUDED_DESTINATION_NAMES,
        ).exclude(resort_name__icontains="Kwebang")
    )


def get_mobile_top_destinations(limit=None):
    """The destinations the app shows, best first: every one of them, or only the first `limit`."""
    destinations = (
        get_mobile_destination_queryset()
        .order_by("-visitor_total", "-monthly_arrivals", "-tourism_rating", "resort_name")
    )
    return list(destinations if limit is None else destinations[:limit])


@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([AllowAny])
def mobile_tourist_registration(request):
    ensure_mobile_reference_data()

    data = normalize_mobile_visit_payload(request.data.copy())
    serializer = TouristRecordSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    record = serializer.save()

    log_activity(
        request,
        MODULE_TOURISM,
        ACTION_CREATE,
        record,
        label=record.full_name,
        record_id=record.survey_id,
    )
    notify_safely(notify_new_tourist_record, record)

    return Response(serializer.data, status=status.HTTP_201_CREATED)
 
 
SCANNER_OPEN_ROLES = {"admin", "tourism"}
SCANNER_RESORT_ROLE = "resort"
NOT_YOUR_RESORT = "This booking is not for your resort."


def scanner_scope(request, refusal):
    """Who may use the staff QR scanner, and which records they may reach: -> (scope, refused).

    admin and tourism: scope None (every record, as it always was). A resort's staff (role "resort"): scope is the id of THEIR resort, and nothing
    else is theirs; an account that is not linked to a resort gets nothing (403). Anyone else: 403 with `refusal`. `refused` is the Response to
    send, or None."""
    try:
        profile = request.user.profile
        user_role = getattr(profile, "role", "")
    except (ObjectDoesNotExist, AttributeError):
        profile, user_role = None, ""

    if user_role in SCANNER_OPEN_ROLES:
        return None, None
    if user_role == SCANNER_RESORT_ROLE:
        if profile.resort_id is None:
            return None, Response(
                {"detail": "This account is not linked to a resort."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return profile.resort_id, None
    return None, Response({"detail": refusal}, status=status.HTTP_403_FORBIDDEN)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mobile_tourist_record_lookup(request):
    """
    Lookup a tourist record by survey_id or search query for the Staff QR Scanner.
    Supports exact ID, partial ID, names, contact, email, and raw QR scan data.
    """
    if not request.user or not request.user.is_authenticated:
        return Response(
            {"detail": "Authentication credentials were not provided."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    scope, refused = scanner_scope(request, "Only tourism staff and administrators can look up visitor records.")
    if refused is not None:
        return refused

    ensure_mobile_reference_data()
    survey_id = request.query_params.get("survey_id", "").strip()
    query = request.query_params.get("query", "").strip() or survey_id

    if not query:
        return Response({"error": "Survey ID or search query is required"}, status=status.HTTP_400_BAD_REQUEST)

    raw_query = query.strip()
    clean_id = raw_query.replace("#", "").strip()

    # If scanned QR is JSON payload
    if (clean_id.startswith("{") and clean_id.endswith("}")) or ("survey_id" in clean_id):
        try:
            parsed = json.loads(clean_id)
            if isinstance(parsed, dict):
                extracted = parsed.get("survey_id") or parsed.get("reference") or parsed.get("id")
                if extracted:
                    clean_id = str(extracted).strip()
        except Exception:
            pass

    # If scanned QR is a URL with query string
    if "survey_id=" in clean_id or "id=" in clean_id:
        try:
            parsed_url = urlparse(clean_id)
            qs = parse_qs(parsed_url.query)
            if "survey_id" in qs and qs["survey_id"]:
                clean_id = qs["survey_id"][0].strip()
            elif "id" in qs and qs["id"]:
                clean_id = qs["id"][0].strip()
        except Exception:
            pass

    def records():
        # A resort's staff search inside their own resort only: a name, a number or an ID of another resort finds nothing.
        found = TouristRecord.objects.select_related(
            "resort", "country", "region", "province", "itinerary", "travel_mode", "boat_type", "visit_purpose"
        )
        return found if scope is None else found.filter(resort_id=scope)

    # Try exact / direct match first
    record = records().filter(
        Q(survey_id__iexact=raw_query)
        | Q(survey_id__iexact=clean_id)
        | Q(survey_id__icontains=clean_id)
        | Q(full_name__icontains=raw_query)
        | Q(first_name__icontains=raw_query)
        | Q(last_name__icontains=raw_query)
        | Q(contact_number__icontains=raw_query)
        | Q(email__icontains=raw_query)
    ).first()

    # If still not found and query has numbers, try matching digits at end of survey_id
    if not record:
        digits = "".join(filter(str.isdigit, clean_id))
        if digits:
            record = records().filter(survey_id__icontains=digits).first()
            if not record and len(digits) >= 5:
                hyphenated = f"{digits[:4]}-{digits[4:]}"
                record = records().filter(survey_id__icontains=hyphenated).first()
            if not record and len(digits) <= 4:
                record = records().filter(survey_id__endswith=digits).first()

    if not record and scope is not None:
        # Only an ID that is exactly another resort's booking says so (the person holds that booking's code); a name, a number or a part of an ID does
        # not tell whether such a visitor is registered somewhere else. The message names no visitor and no resort.
        if TouristRecord.objects.filter(Q(survey_id__iexact=raw_query) | Q(survey_id__iexact=clean_id)).exists():
            return Response({"error": NOT_YOUR_RESORT}, status=status.HTTP_404_NOT_FOUND)

    if not record:
        return Response({"error": f"No visitor registration found for '{query}'"}, status=status.HTTP_404_NOT_FOUND)

    data = TouristRecordSerializer(record).data
    data["resort_name"] = record.resort.resort_name if record.resort else ""
    data["region_name"] = getattr(record.region, "name", "") if record.region else ""
    data["province_name"] = getattr(record.province, "name", "") if record.province else ""
    data["country_name"] = getattr(record.country, "name", "") if record.country else ""
    data["itinerary_name"] = getattr(record.itinerary, "name", "") if record.itinerary else ""
    data["travel_mode_name"] = getattr(record.travel_mode, "name", "") if record.travel_mode else ""
    data["boat_type_name"] = getattr(record.boat_type, "name", "") if record.boat_type else ""
    data["visit_purpose_name"] = getattr(record.visit_purpose, "name", "") if record.visit_purpose else ""
    return Response(data)


@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([IsAuthenticated])
def mobile_tourist_record_check_in(request):
    """
    Resort Staff Check-In action: records the ARRIVAL (status 'arrived', who received the visitor, and when). It changes nothing else of the record.
    """
    if not request.user or not request.user.is_authenticated:
        return Response(
            {"detail": "Authentication credentials were not provided."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    scope, refused = scanner_scope(request, "Only tourism staff and administrators can check in tourists.")
    if refused is not None:
        return refused

    ensure_mobile_reference_data()
    survey_id = (request.data.get("survey_id") or request.data.get("surveyId") or "").strip()
    if not survey_id:
        return Response({"error": "Survey ID is required"}, status=status.HTTP_400_BAD_REQUEST)

    record = get_object_or_404(TouristRecord, survey_id__iexact=survey_id)
    if scope is not None and record.resort_id != scope:
        # Nothing of the record is read, let alone changed, and the answer names neither the visitor nor the other resort.
        return Response({"error": NOT_YOUR_RESORT}, status=status.HTTP_404_NOT_FOUND)
    record.status = BOOKING_STATUS_ARRIVED
    # Who received the visitor, and when (the last check-in, when it is done again). Set only here, after the refusals above.
    record.checked_in_by = request.user
    record.checked_in_at = timezone.now()

    # The counts are not changed from the door: the visitor paid before arriving, and the count they paid for is already in the record. A count sent
    # (an older version of the app still sends them) is IGNORED, not refused: the check-in is still done, and the record keeps its counts.
    record.save()

    log_activity(
        request,
        MODULE_TOURISM,
        ACTION_UPDATE,
        record,
        label=f"Verified check-in for {record.full_name}",
        record_id=record.survey_id,
    )

    data = TouristRecordSerializer(record).data
    data["resort_name"] = record.resort.resort_name if record.resort else ""
    return Response({"message": "Tourist successfully checked in and recorded!", "record": data})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mobile_tourist_record_history(request):
    """
    The Staff History Log: the records THIS account checked in, the latest scan first. It is the log of one's own scans, for every role (the whole list of
    arrivals is Arrival Monitoring on the web). A record nobody has checked in is not in it, and a record checked in by someone else is not either.
    """
    if not request.user or not request.user.is_authenticated:
        return Response(
            {"detail": "Authentication credentials were not provided."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    scope, refused = scanner_scope(request, "Only tourism staff and administrators can view tourist history.")
    if refused is not None:
        return refused

    ensure_mobile_reference_data()
    resort_id = request.query_params.get("resort_id")
    search = request.query_params.get("search", "").strip()

    records = TouristRecord.objects.select_related(
        "resort", "country", "region", "province", "itinerary", "travel_mode", "boat_type", "visit_purpose"
    ).filter(checked_in_by=request.user, checked_in_at__isnull=False)

    if scope is None and resort_id:
        # (the resort_id the client sent is used by the tourism office and the admin, as before; a resort's staff see their own scans, whatever they send)
        records = records.filter(resort_id=resort_id)

    if search:
        records = records.filter(
            Q(survey_id__icontains=search) | Q(full_name__icontains=search) | Q(resort__resort_name__icontains=search)
        )

    records = records.order_by("-checked_in_at", "-pk")[:40]

    rows = []
    for r in records:
        d = TouristRecordSerializer(r).data
        d["resort_name"] = r.resort.resort_name if r.resort else ""
        d["region_name"] = (
            getattr(r.region, "region_name", None)
            or getattr(r.region, "name", "")
            if r.region
            else ""
        )
        d["province_name"] = (
            getattr(r.province, "province_name", None)
            or getattr(r.province, "name", "")
            if r.province
            else ""
        )
        rows.append(d)

    return Response({"count": len(rows), "records": rows})


@api_view(["GET", "POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([AllowAny])
@throttle_classes([PassStatusRateThrottle])
def mobile_tourist_record_status(request):
    """Where a tourist's own pass stands now: its status, when it was checked in, and its destination. Nothing else.

    POST and GET both. THE APP ASKS WITH A POST: the contact number is then in the body, and not in the address, which is written to the server's
    access log. THE GET STAYS, ON PURPOSE: build 9 of the mobile app (1.2.0+9) is installed on phones and asks with a GET (reference and contact in the
    query string). Without it those phones would get a 405, the catch in the app would swallow it, and the passes on them would stop updating (a scanned
    or cancelled pass would never show it), with nothing on the screen to say why. The two answer the same, through the same lookup and the same limit.
    IT CAN BE REMOVED when no build 9 (or older build that asks with a GET) is in use any more: when every phone has the build that POSTs. Until
    then the number of a build 9 phone still reaches the access log; only the new build stops that.

    Public lookup of one's own record, the way the sanitation report history is (mobile_sanitation_report_history): both the survey ID printed on
    the pass and the exact contact number used are required. Either alone (or a partial number) would let anyone list other people's records.
    The survey ID is not case sensitive; the contact number is compared by its digits (normalize_contact_digits).

    A record that does not exist and a record with another contact number answer the same: nothing. It is never said which of the two was wrong.
    The answer holds no name, no email and no contact number: the app already has them, and the answer is for the status.

    The survey ID is printed on the pass, so it is no secret, and the contact number is the only thing left to guess: the lookups that FAIL are
    counted per client address and limited (PassStatusRateThrottle, which says why and how much). A lookup with a missing key guesses nothing and
    is not counted.
    """
    source = request.data if request.method == "POST" else request.query_params
    reference = str(source.get("reference") or "").strip()
    contact = str(source.get("contact") or "").strip()

    if not reference or not contact:
        return Response(
            {"detail": "Enter both the contact number and the survey ID from your pass."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    wanted_contact = normalize_contact_digits(contact)
    record = TouristRecord.objects.select_related("resort").filter(survey_id__iexact=reference).first()
    matches = (
        [record]
        if record is not None
        and wanted_contact
        and normalize_contact_digits(record.contact_number) == wanted_contact
        else []
    )

    if not matches:
        PassStatusRateThrottle.record_failure(request)

    return Response(
        {
            "rows": [serialize_mobile_pass_status(item) for item in matches],
            "summary": {"total": len(matches)},
        }
    )


def serialize_mobile_pass_status(record):
    """What the answer holds. An explicit list, on purpose: a field added to the record later does NOT reach this public answer."""
    return {
        "status": record.status,
        "checked_in_at": record.checked_in_at.isoformat() if record.checked_in_at else None,
        "destination_id": record.resort_id,
        "destination_name": record.resort.resort_name,
    }


# A review is for a person who has really been to the place: they have a pass for THAT destination, and the pass was scanned on arrival. One message for
# every way of failing the check (no pass, another number, another destination, not arrived yet, not sent at all): it is never said which of them it was,
# so the answer cannot be used to find out what a pass number or a contact number belongs to.
REVIEW_NEEDS_A_VISIT_MESSAGE = (
    "You can only review a place you have visited: your visit there must be registered and scanned on arrival."
)


def review_names_a_visit(data):
    """True when the post carries BOTH a survey ID and a contact number (with digits): it names a visit, right or wrong."""
    return bool(str(data.get("survey_id") or "").strip() and normalize_contact_digits(data.get("contact_number")))


def visit_for_review(data, destination_id):
    """The TouristRecord that lets this review be taken, or None. It is the one the survey ID names, and ALL of these must be so: the survey ID names a TouristRecord, the contact number is that record's (compared by its digits,
    normalize_contact_digits), the record's resort is the destination being reviewed, and the record's status is arrived (it was scanned).

    An archived record is accepted: the archive is about the table of Record Management, not about the arrival.
    """
    survey_id = str(data.get("survey_id") or "").strip()
    contact = normalize_contact_digits(data.get("contact_number"))
    if not survey_id or not contact:
        return None
    record = TouristRecord.objects.filter(survey_id__iexact=survey_id).first()
    if (
        record is not None
        and normalize_contact_digits(record.contact_number) == contact
        and record.resort_id == parse_mobile_int(destination_id, -1)
        and record.status == BOOKING_STATUS_ARRIVED
    ):
        return record
    return None


def visit_allows_review(data, destination_id):
    """True when visit_for_review finds the visit that lets this review be taken."""
    return visit_for_review(data, destination_id) is not None


# The most reviews one visit can have in the answer of mobile_feedback_replies (a visit has one or two; this only keeps the answer small).
FEEDBACK_REPLIES_MAX = 50


@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([AllowAny])
@throttle_classes([FeedbackReplyRateThrottle])
def mobile_feedback_replies(request):
    """Has the office answered MY reviews? What stands now, for the reviews that were written with this visit's pass. Nothing else.

    A tourist has no account, so the key is the pass: the survey ID printed on it AND the exact contact number used, as the pass status is asked.
    Either alone would let anyone list other people's reviews. It is a POST so that the contact number is in the body and not in the address, which
    is written to the server's access log. The survey ID is not case sensitive; the contact number is compared by its digits.

    A visit that does not exist and a visit with another contact number answer the same: no rows. It is never said which of the two was wrong. An
    answer that is right but has no reviews is also no rows, and is not counted as a failed guess.

    Only reviews that carry THIS visit's survey ID (written with it, see FeedbackEntry.survey_id) are in the answer: never another person's review, never
    one written before the column existed (those are not guessed to belong to anybody), never one of the same destination written with another pass.
    Each row holds exactly three things, written out here on purpose (a field added to the model later does NOT reach this public answer):
    id (the review's own number), destination_id (so the app can match it) and reply (the office's words, "" when it has not answered).
    No name, no email, no contact number, no message, no photo, no staff name, no moderation state.

    The lookups that FAIL are counted per client address and limited (FeedbackReplyRateThrottle). A request with a missing key guesses nothing and is
    not counted.
    """
    reference = str(request.data.get("reference") or "").strip()
    contact = str(request.data.get("contact") or "").strip()

    if not reference or not contact:
        return Response(
            {"detail": "Enter both the contact number and the survey ID from your pass."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    wanted_contact = normalize_contact_digits(contact)
    record = TouristRecord.objects.filter(survey_id__iexact=reference).first()
    if record is None or not wanted_contact or normalize_contact_digits(record.contact_number) != wanted_contact:
        FeedbackReplyRateThrottle.record_failure(request)
        return Response({"rows": [], "summary": {"total": 0}})

    entries = FeedbackEntry.objects.filter(survey_id=record.survey_id).order_by("id")[:FEEDBACK_REPLIES_MAX]
    rows = [{"id": entry.pk, "destination_id": entry.destination_id, "reply": entry.reply} for entry in entries]
    return Response({"rows": rows, "summary": {"total": len(rows)}})


@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([AllowAny])
@throttle_classes([ReviewVisitRateThrottle])
def mobile_feedback_submit(request):
    ensure_mobile_reference_data()

    # Multipart input arrives as a QueryDict. DRF treats form input for a JSONField as a JSON
    # *string*, so a list of photo URLs put in it becomes "['https://...']" (invalid JSON) and is
    # rejected with "photos: Value must be valid JSON". Use a plain dict so the list stays a list.
    data = request.data.dict() if hasattr(request.data, "dict") else dict(request.data)
    # The tourism office's reply is the staff's to write (feedback_detail): the public form has no such field, and a sender must not be
    # able to put words in the office's mouth, which the app then shows under the review.
    data.pop("reply", None)
    destination_id = (
        data.get("destinationId")
        or data.get("destination_id")
        or data.get("resort_id")
    )
    data["destinationId"] = destination_id

    # Before anything is read or saved (a photo included): a review is for someone who has been there, and the server says so, not only the app
    # (the app hides the button, but anyone can post here). The web's own POST /api/feedback/ has its own login and is not this.
    visit = visit_for_review(data, destination_id)
    if visit is None:
        if review_names_a_visit(data):
            # A survey ID and a number that do not make a visit are a guess: counted per client address, and limited (ReviewVisitRateThrottle,
            # which says why and how much). A post with one of them missing guesses nothing and is not counted.
            ReviewVisitRateThrottle.record_failure(request)
        return Response(
            {"error": REVIEW_NEEDS_A_VISIT_MESSAGE, "detail": REVIEW_NEEDS_A_VISIT_MESSAGE},
            status=status.HTTP_403_FORBIDDEN,
        )

    data["reviewer"] = data.get("reviewer") or data.get("full_name") or "Mobile User"
    data["date"] = data.get("date") or timezone.localdate().isoformat()
    data["title"] = data.get("title") or "Mobile tourism feedback"
    data["rating"] = parse_mobile_int(data.get("rating"), 5)
    data["status"] = data.get("status") or feedback_status_from_rating(data["rating"])
    data["message"] = append_sanitation_feedback(
        data.get("message") or data.get("comment") or "",
        data,
    )

    photos = []
    uploads = (
        request.FILES.getlist("photo")
        or request.FILES.getlist("photos")
        or request.FILES.getlist("image")
        or request.FILES.getlist("images")
    )
    if len(uploads) > MAX_FEEDBACK_PHOTOS:
        message = f"A maximum of {MAX_FEEDBACK_PHOTOS} photos is allowed."
        return Response(
            {"error": message, "detail": message},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if uploads:
        try:
            # Validate every photo first so a bad one never leaves earlier ones in storage.
            for upload in uploads:
                validate_image_file(upload, strict=True)
            for upload in uploads:
                photos.append(save_image_file(upload, "feedback", strict=True))
        except UploadValidationError as val_err:
            return Response(
                {"error": val_err.message, "detail": val_err.message},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except StorageServiceError as stor_err:
            return Response(
                {"error": stor_err.message, "detail": stor_err.message},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
    elif data.get("photos") and isinstance(data.get("photos"), list):
        photos = data.get("photos")

    data["photos"] = photos

    serializer = FeedbackEntrySerializer(data=data)
    serializer.is_valid(raise_exception=True)
    # The survey ID of the visit that was just checked is kept with the review (and only here, after the check): it is how its writer can later ask
    # whether the office has answered it. The serializer does not list it, so it is neither read from the post nor shown.
    entry = serializer.save(survey_id=visit.survey_id)

    log_activity(
        request,
        MODULE_TOURISM,
        ACTION_CREATE,
        entry,
        label=entry.title,
        record_id=entry.pk,
    )
    notify_safely(notify_new_feedback, entry)

    # The answer to the sender is what they sent, as it always was. The
    # moderation fields are for staff and are not part of it.
    answer = {
        key: value
        for key, value in serializer.data.items()
        if key not in ("is_hidden", "hidden_at", "hidden_by_display")
    }
    return Response(answer, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([AllowAny])
@throttle_classes([CommunityReportIpRateThrottle, CommunityReportContactRateThrottle])
def mobile_sanitation_report_submit(request):
    try:
        ensure_mobile_barangays()
        from collections.abc import Mapping
        if not isinstance(request.data, Mapping):
            return Response({"detail": "Expected a JSON object or form fields.",
                             "errors": {"non_field_errors": ["Expected an object."]}}, status=400)
        fields = copy_request_fields(request)
        unexpected_uploads = set(request.FILES) - {"photo", "image"}
        if unexpected_uploads:
            return Response({"errors": {key: ["This upload field is not allowed."]
                                        for key in sorted(unexpected_uploads)}}, status=400)
        # Existing Flutter photo submissions remain supported; the new web form
        # will not expose photos in this phase.
        uploads = request.FILES.getlist("photo") or request.FILES.getlist("image")
        public_input = PublicSanitaryComplaintSubmissionSerializer(data=fields)
        if not public_input.is_valid():
            first_errors = next(iter(public_input.errors.values()))
            return Response({"detail": str(first_errors[0]),
                             "errors": public_input.errors}, status=400)
        data = dict(public_input.validated_data)
        submission_id = data.pop("client_submission_id", "") or None
        fingerprint = submission_fingerprint(data, uploads)

        def retry_response(existing):
            proof = matching_submission(existing, fingerprint)
            if proof is None:
                return Response({
                    "code": "submission_conflict",
                    "detail": "This submission identifier cannot be reused for these details.",
                }, status=status.HTTP_409_CONFLICT)
            return Response(public_receipt(existing, proof["priority"]), status=200)

        if submission_id:
            existing = find_existing_community_report(submission_id)
            if existing is not None:
                return retry_response(existing)

        data.update(
            complaint_id=generate_complaint_id(), status=COMPLAINT_STATUS_PENDING,
            reported_date=timezone.localdate().isoformat(),
            priority=community_report_category(data["category"])[1],
        )
        for key in ("latitude", "longitude"):
            if data.get(key) is None or abs(data[key]) < 0.0001:
                data.pop(key, None)
        # Validate all report fields before writing any photo to storage.
        serializer = SanitaryComplaintSerializer(data=data, context={
            "request": request, "complaint_location_origin": "reporter_provided"})
        if not serializer.is_valid():
            return Response({"detail": "Please check the submitted fields.",
                             "errors": serializer.errors}, status=400)
        if uploads:
            try:
                saved_urls = [save_image_file(upload, "complaints") for upload in uploads]
                data["photo_documentation"] = ",".join(saved_urls)
            except UploadValidationError as error:
                return Response({"error": error.message, "detail": error.message}, status=400)
            except StorageServiceError as error:
                return Response({"error": error.message, "detail": error.message}, status=503)

        try:
            with transaction.atomic():
                complaint = serializer.save(
                    client_submission_id=submission_id,
                    photo_documentation=data.get("photo_documentation", ""),
                )
                if submission_id:
                    record_submission(complaint, fingerprint)
                log_activity(
                    request, MODULE_SANITATION, ACTION_CREATE, complaint,
                    label=complaint.category, record_id=complaint.complaint_id,
                )
                # Only a NEW report: a replayed client_submission_id returns before this point.
                notify_event_safely("community_report_submitted", complaint, request.user)
        except IntegrityError:
            existing = find_existing_community_report(submission_id) if submission_id else None
            if existing is None:
                raise
            return retry_response(existing)
        CommunityReportContactRateThrottle.record_success(request)
        return Response(public_receipt(complaint, complaint.priority), status=201)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).exception("Error in mobile_sanitation_report_submit: %s", exc)
        message = "Server problem. Please try again later."
        return Response({"error": message, "detail": message}, status=500)


@api_view(["GET"])
@permission_classes([AllowAny])
def mobile_sanitation_report_history(request):
    ensure_mobile_barangays()

    contact = (request.query_params.get("contact") or "").strip()
    reference = (request.query_params.get("reference") or "").strip()

    # Public lookup of one's own report: both the complaint ID from the receipt
    # and the exact contact number used are required. Either alone (or a
    # partial number) would let anyone list other people's reports.
    if not contact or not reference:
        return Response(
            {"detail": "Enter both the contact number and the complaint ID from your receipt."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    wanted_contact = normalize_contact_digits(contact)
    complaint = SanitaryComplaint.objects.filter(complaint_id__iexact=reference).first()
    matches = (
        [complaint]
        if complaint is not None
        and wanted_contact
        and normalize_contact_digits(complaint.contact_number) == wanted_contact
        else []
    )

    return Response(
        {
            "rows": [serialize_mobile_sanitation_complaint(item) for item in matches],
            "summary": {
                "total": len(matches),
            },
        }
    )


def copy_request_fields(request):
    """A mutable copy of the request's fields, without its uploaded files.

    request.data also holds the uploads, and QueryDict.copy() deep-copies
    every value. A photo over FILE_UPLOAD_MAX_MEMORY_SIZE (2.5 MB) is spooled
    to a temporary file, which cannot be deep-copied ("cannot pickle
    'BufferedRandom' instances"), so the uploads are left out here and read
    from request.FILES instead.
    """
    data = request.data
    if not isinstance(data, QueryDict):
        return data.copy()
    fields = QueryDict(mutable=True)
    for key, values in data.lists():
        kept = [value for value in values if not isinstance(value, UploadedFile)]
        if kept:
            fields.setlist(key, kept)
    return fields


def community_report_submission_id(request):
    """The form's client_submission_id (at most 64 characters), or None."""
    data = getattr(request, "data", {}) or {}
    if not hasattr(data, "get"):
        return None
    value = str(data.get("client_submission_id") or "").strip()
    return value if 0 < len(value) <= 64 else None


def official_barangay_name(name):
    """The api_barangay spelling of an active barangay, ignoring case and
    extra spaces; None when the name is not an active Mauban barangay."""
    wanted = " ".join(str(name or "").split()).lower()
    if not wanted:
        return None
    for official in Barangay.objects.filter(is_active=True).values_list("name", flat=True):
        if " ".join(official.split()).lower() == wanted:
            return official
    return None


def find_existing_community_report(submission_id):
    return SanitaryComplaint.objects.filter(client_submission_id=submission_id).first()


PH_MOBILE_NUMBER = re.compile(r"^09\d{9}$")


def community_report_identity_error(name, contact):
    """Message for a missing name or an invalid contact number, else ""."""
    if not str(name or "").strip():
        return "Please enter your name."
    if not PH_MOBILE_NUMBER.match(normalize_contact_digits(contact)):
        return "Please enter a valid mobile number (e.g. 09171234567)."
    return ""


def normalize_contact_digits(value):
    """Digits only, with a Philippine +63 prefix folded to a leading 0."""
    digits = "".join(character for character in str(value or "") if character.isdigit())
    if digits.startswith("63") and len(digits) == 12:
        digits = "0" + digits[2:]
    return digits


@api_view(["GET"])
@permission_classes([AllowAny])
def mobile_sanitation_permit_verify(request):
    ensure_initial_sanitation_data()

    raw_code = (
        request.query_params.get("code")
        or request.query_params.get("permit_number")
        or request.query_params.get("reference")
        or ""
    )
    code = normalize_mobile_lookup_code(raw_code)

    if not code:
        return Response(
            {"detail": "Enter or scan a sanitary permit code."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Public lookup: the permit number only, never a business name or record
    # id, so records cannot be enumerated. The answer confirms the permit and
    # nothing about the owner, contact details, address or location.
    establishment = (
        SanitaryEstablishment.objects.select_related("business_type")
        .filter(permit_number__iexact=code)
        .exclude(permit_number="")
        .first()
    )

    if establishment is None:
        return Response(
            {
                "verified": False,
                "detail": "No sanitary permit record matched this code.",
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    if establishment.is_archived:
        # Not a valid permit. A non-2xx answer: the installed app shows `detail` as the result
        # (it treats any 200 as a confirmed permit).
        return Response(
            {"verified": False, "status": "closed", "detail": PERMIT_VERIFY_CLOSED_MESSAGE},
            status=status.HTTP_410_GONE,
        )

    return Response(
        {
            "verified": True,
            "establishment": {
                "business_name": establishment.business_name,
                "business_type_name": establishment.business_type.name,
                "barangay": establishment.barangay,
                "permit_number": establishment.permit_number,
            },
            "permit": {
                "permit_number": establishment.permit_number,
                "permit_status": establishment.permit_status,
                "permit_status_label": establishment.get_permit_status_display(),
                "permit_issued_date": date_to_iso(
                    establishment.permit_issued_date
                ),
                "permit_expiry_date": date_to_iso(
                    establishment.permit_expiry_date
                ),
            },
        }
    )

OWNER_STATUS_NOT_FOUND = "Tracking code not found. Check the code on your Owner's Slip."


def no_store(view):
    """Cache-Control: no-store on every answer of the view, including the
    ones DRF makes itself (429, 405)."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response

    return wrapped


@no_store
@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([OwnerStatusRateThrottle])
def mobile_sanitation_establishment_status(request):
    """Establishment Portal: the owner's permit status by private tracking code.

    No login. Every wrong code (wrong, empty, malformed, replaced) gets the
    same 404, and only those count toward the per-address limit.
    """
    data = request.data if hasattr(request.data, "get") else {}
    try:
        establishment = find_establishment_by_code(data.get("code"))
    except TrackingCodeNotConfigured:
        return Response(
            {"detail": NOT_CONFIGURED_MESSAGE},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if establishment is None:
        OwnerStatusRateThrottle.record_failure(request)
        return Response(
            {"detail": OWNER_STATUS_NOT_FOUND},
            status=status.HTTP_404_NOT_FOUND,
        )
    return Response(owner_status_payload(establishment, timezone.localdate()))


MOBILE_SANITATION_BUSINESS_TYPES_CACHE_KEY = "mobile_sanitation_business_types_v1"
MOBILE_SANITATION_BUSINESS_TYPES_CACHE_TIMEOUT = 900  # 15 minutes


def get_cached_sanitary_business_types():
    data = cache.get(MOBILE_SANITATION_BUSINESS_TYPES_CACHE_KEY)
    if data is None:
        data = SanitaryBusinessTypeSerializer(
            SanitaryBusinessType.objects.prefetch_related("requirements").all(),
            many=True,
        ).data
        cache.set(
            MOBILE_SANITATION_BUSINESS_TYPES_CACHE_KEY,
            data,
            timeout=MOBILE_SANITATION_BUSINESS_TYPES_CACHE_TIMEOUT,
        )
    return data


@api_view(["GET"])
@permission_classes([IsAuthenticated])
@module_required("sanitation")
def mobile_sanitation_staff_bootstrap(request):
    """Sanitation staff records for the mobile staff app (admin/sanitation only).

    Owners, contact numbers, permit numbers, complaints, households and
    inspectors are staff data, so they are served here behind login instead of
    in the public bootstrap. Shapes match what the mobile app already parses.
    """
    ensure_initial_sanitation_data()
    ensure_initial_household_data()

    payload = build_sanitation_staff_payload()
    return Response(
        {
            "establishments": payload["establishments"],
            "inspections": payload["inspections"],
            "complaintData": payload["complaintData"],
            "householdRecords": payload["householdRecords"],
            "notifications": payload["notifications"],
        }
    )


def build_sanitation_staff_payload():
    today = timezone.localdate()

    # Archived (closed) establishments, and their inspections, are not sent to the staff app:
    # they cannot be inspected, and the installed app builds its due list from these rows.
    establishments = list(
        with_establishment_rollups(
            SanitaryEstablishment.objects.select_related("business_type").filter(is_archived=False)
        )
    )
    inspections = SanitaryInspection.objects.select_related(
        "establishment",
        "establishment__business_type",
    ).filter(establishment__is_archived=False).prefetch_related("checklist_items")[:25]
    household_records = HouseholdSanitationRecord.objects.all()

    all_complaints = list(
        SanitaryComplaint.objects.order_by("-reported_date", "-id")
    )
    open_complaints = [
        c for c in all_complaints
        if c.status not in (COMPLAINT_STATUS_RESOLVED, COMPLAINT_STATUS_REJECTED)
    ]
    complaints = open_complaints[:50]
    notification_open_complaints = open_complaints[:3]

    thirty_days_later = today + timedelta(days=30)
    expiring_establishments = [
        e for e in establishments
        if e.permit_expiry_date and today <= e.permit_expiry_date <= thirty_days_later
    ]
    expiring_establishments.sort(key=lambda e: (e.permit_expiry_date, e.id))
    notification_expiring_permits = expiring_establishments[:3]

    total_complaints = len(all_complaints)
    pending_complaints = sum(1 for c in all_complaints if c.status == COMPLAINT_STATUS_PENDING)
    open_complaints_count = len(open_complaints)

    return {
        "establishments": [
            serialize_mobile_sanitation_establishment(item)
            for item in establishments
        ],
        "inspections": [
            serialize_mobile_sanitation_inspection(item) for item in inspections
        ],
        "complaintData": {
            "summary": {
                "total": total_complaints,
                "pending": pending_complaints,
                "open": open_complaints_count,
            },
            "rows": [
                serialize_mobile_sanitation_complaint(item, include_location_provenance=True)
                for item in complaints
            ],
        },
        "householdRecords": [
            serialize_mobile_household_record(item) for item in household_records
        ],
        "notifications": build_mobile_sanitation_notifications(
            expiring_permits=notification_expiring_permits,
            open_complaints=notification_open_complaints,
        ),
    }


@api_view(["GET"])
@permission_classes([AllowAny])
def mobile_sanitation_bootstrap(request):
    """Public sanitation data only: business types, barangays and advisories.

    Establishments, owners, permit numbers, inspections, complaints and
    households are staff records served by the authenticated staff bootstrap.
    Their keys stay here as empty lists so already-installed apps still parse
    the response; dashboardData and permitData were unused by the app.
    """
    ensure_initial_sanitation_data()
    ensure_mobile_barangays()

    return Response(
        {
            "businessTypes": get_cached_sanitary_business_types(),
            "establishments": [],
            "inspections": [],
            "complaintData": {"summary": {}, "rows": []},
            "householdRecords": [],
            "barangays": get_cached_active_barangays(),
            "reportCategories": list(COMMUNITY_REPORT_CATEGORY_PRIORITIES),
            "notifications": build_mobile_sanitation_notifications(
                expiring_permits=[],
                open_complaints=[],
            ),
        }
    )


def serialize_mobile_sanitation_establishment(establishment):
    return {
        **sanitation_location_details(establishment),
        "id": establishment.id,
        "business_name": establishment.business_name,
        "owner_name": establishment.owner_name,
        "business_type": establishment.business_type_id,
        "business_type_name": establishment.business_type.name,
        "inspection_frequency": establishment.inspection_frequency,
        "permit_size": establishment.permit_size,
        "barangay": establishment.barangay,
        "address": establishment.address,
        "contact_number": establishment.contact_number,
        "has_permit": establishment.has_permit,
        "permit_number": establishment.permit_number,
        "permit_issued_date": date_to_iso(establishment.permit_issued_date),
        "permit_expiry_date": date_to_iso(establishment.permit_expiry_date),
        "compliance_status": establishment.compliance_status,
        "compliance_status_label": establishment.get_compliance_status_display(),
        "permit_status": establishment.permit_status,
        "permit_status_label": establishment.get_permit_status_display(),
        "latitude": establishment.latitude,
        "longitude": establishment.longitude,
        "open_complaints": getattr(establishment, "open_complaints_count", 0),
    }


def serialize_mobile_sanitation_inspection(inspection):
    establishment = inspection.establishment
    return {
        "id": inspection.id,
        "establishment": establishment.id,
        "establishment_name": establishment.business_name,
        "establishment_address": establishment.address,
        "business_type_name": establishment.business_type.name,
        "barangay": establishment.barangay,
        "inspector_name": inspection.inspector_name,
        "inspection_date": date_to_iso(inspection.inspection_date),
        "next_due_date": date_to_iso(inspection.next_due_date),
        "status_after_inspection": inspection.status_after_inspection,
        "status_after_inspection_label": (
            inspection.get_status_after_inspection_display()
        ),
    }


def serialize_mobile_sanitation_complaint(complaint, *, include_location_provenance=False):
    data = {
        "id": complaint.id,
        "complaint_id": complaint.complaint_id,
        "category": complaint.category,
        "barangay": complaint.barangay,
        "location_address": complaint.location_address,
        "reported_date": date_to_iso(complaint.reported_date),
        "status": complaint.status,
        "status_label": complaint.get_status_display(),
        "priority": complaint.priority,
        "description": complaint.description,
        "latitude": complaint.latitude if complaint.latitude is not None and math.isfinite(complaint.latitude) else None,
        "longitude": complaint.longitude if complaint.longitude is not None and math.isfinite(complaint.longitude) else None,
        "assigned_inspector": complaint.assigned_inspector,
        "inspection_scheduled_date": date_to_iso(
            complaint.inspection_scheduled_date
        ),
        "inspection_scheduled_time": (
            complaint.inspection_scheduled_time.strftime("%H:%M")
            if complaint.inspection_scheduled_time
            else ""
        ),
        "inspection_schedule_note": complaint.inspection_schedule_note,
        "inspection_notify_reporter": complaint.inspection_notify_reporter,
        "action_taken": complaint.action_taken,
        "resolved_date": date_to_iso(complaint.resolved_date),
    }
    if include_location_provenance:
        data.update(location_source=complaint.location_source,
                    map_location_eligible=complaint.map_location_eligible)
    return data


def serialize_mobile_household_record(record):
    return {
        **sanitation_location_details(record),
        "id": record.id,
        "household_code": record.household_code,
        "household_head": record.household_head,
        "barangay": record.barangay,
        "address": record.address,
        "house_number": record.house_number,
        "sitio": record.sitio,
        "male_count": record.male_count,
        "female_count": record.female_count,
        "toilet_type": record.toilet_type,
        "septic_tank_type": record.septic_tank_type,
        "water_level": record.water_level,
        "water_source": record.water_source,
        "waste_disposal": record.waste_disposal,
        "status": record.status,
        "latitude": record.latitude,
        "longitude": record.longitude,
        "last_survey_date": date_to_iso(record.last_survey_date),
        # Staff-only (authenticated staff bootstrap), exact text; older apps ignore the key.
        "remarks": record.remarks,
    }


def date_to_iso(value):
    return value.isoformat() if value else ""


def reject_unconfigured_before_upload(data):
    """Storage does not roll back, so a photo must not be saved for a finalization that will be blocked.

    Takes no lock (none may be held during an upload); the serializer checks again under the lock.
    Covers the zero-requirement block and the B5 date and base checks, not the checklist rows.
    """
    fields = SanitaryInspectionCreateSerializer().fields
    try:
        inspection_date = fields["inspection_date"].to_internal_value(data.get("inspection_date"))
        reject_future_date(inspection_date)
        establishment = fields["establishment"].to_internal_value(data.get("establishment"))
        # An archived establishment takes no inspection (draft or final): refuse before storage.
        ensure_not_archived(establishment)
        if fields["is_draft"].to_internal_value(data["is_draft"]):
            return
        base_sent = "base_inspection_id" in data
        base_id = None
        if base_sent and data.get("base_inspection_id") not in (None, ""):
            base_id = fields["base_inspection_id"].to_internal_value(data.get("base_inspection_id"))
    except serializers.ValidationError:
        raise  # Invalid admission fields must not reach external storage.
    ensure_requirements_configured(establishment)
    check_against_current(establishment, inspection_date, base_sent, base_id)


@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([IsAuthenticated])
@transaction.atomic
def mobile_sanitation_inspection_submit(request):
    if not request.user or not request.user.is_authenticated:
        return Response(
            {"detail": "Authentication credentials were not provided."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        user_role = getattr(request.user.profile, "role", "")
    except (ObjectDoesNotExist, AttributeError):
        user_role = ""

    if user_role not in {"admin", "sanitation"}:
        return Response(
            {"detail": "Only sanitation inspectors and administrators can submit inspections."},
            status=status.HTTP_403_FORBIDDEN,
        )

    ensure_initial_sanitation_data()

    data = copy_request_fields(request)
    # Attribution belongs to the authenticated account, never a client-supplied name.
    data["inspector_name"] = request.user.get_full_name().strip() or request.user.username
    data["inspection_date"] = (
        data.get("inspection_date") or timezone.localdate().isoformat()
    )
    # The serializer computes the status and ignores the one the distributed app sends.
    data["is_draft"] = data.get("is_draft", False)
    upload = request.FILES.get("photo") or request.FILES.get("image")

    if upload and not data.get("photo_documentation"):
        reject_unconfigured_before_upload(data)
        try:
            data["photo_documentation"] = save_image_file(upload, "inspections")
        except UploadValidationError as val_err:
            return Response(
                {"error": val_err.message, "detail": val_err.message},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except StorageServiceError as stor_err:
            return Response(
                {"error": stor_err.message, "detail": stor_err.message},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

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

    return Response(
        SanitaryInspectionSerializer(inspection).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@parser_classes([JSONParser, FormParser, MultiPartParser])
@permission_classes([IsAuthenticated])
def mobile_household_survey_submit(request):
    if not request.user or not request.user.is_authenticated:
        return Response(
            {"detail": "Authentication credentials were not provided."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        user_role = getattr(request.user.profile, "role", "")
    except (ObjectDoesNotExist, AttributeError):
        user_role = ""

    if user_role not in {"admin", "sanitation"}:
        return Response(
            {"detail": "Only sanitation inspectors and administrators can submit household surveys."},
            status=status.HTTP_403_FORBIDDEN,
        )

    ensure_mobile_barangays()

    data = request.data.copy()
    data["household_code"] = data.get("household_code") or generate_household_code()
    data["household_head"] = (
        data.get("household_head") or data.get("head") or data.get("full_name") or ""
    )
    data["barangay"] = data.get("barangay") or "Unspecified"
    # Preserve the mobile POST/upsert's omitted-count zero defaults, but never
    # truncate or replace a supplied invalid count. PositiveIntegerField's
    # portable database range is 0..2147483647 (independent of SQLite storage).
    count_field = serializers.IntegerField(min_value=0, max_value=2147483647)
    for field in ("male_count", "female_count"):
        try:
            data[field] = count_field.run_validation(data.get(field, 0))
        except serializers.ValidationError as error:
            raise serializers.ValidationError({field: error.detail})
    data["toilet_type"] = data.get("toilet_type") or "water_sealed"
    data["water_level"] = data.get("water_level") or "level_3"
    data["waste_disposal"] = data.get("waste_disposal") or "collected"
    data["status"] = household_status_from_payload(data)
    data["last_survey_date"] = data.get("last_survey_date") or timezone.localdate().isoformat()

    household_code = data.get("household_code")
    instance = None
    if household_code:
        instance = HouseholdSanitationRecord.objects.filter(household_code=household_code).first()

    if instance:
        serializer = HouseholdSanitationRecordSerializer(instance, data=data, partial=True)
    else:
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
    if instance is None:  # an upsert of an existing household code is not a new household
        notify_event_safely("household_created", record, request.user)

    return Response(serializer.data, status=status.HTTP_201_CREATED)


def build_mobile_notifications():
    # Public: anyone can read these without a login, and the app shows them to
    # every user. Only the public advisories the Tourism Office wrote (and the
    # general ones); never a tourist record (no name, survey ID or booking),
    # under any parameter. There is no computed "trending" notice any more: it
    # had no threshold and said "0 recorded visitor arrivals in the tourism
    # guide data" when nobody had arrived.
    notifications = []

    now = timezone.now()
    advisories = (
        Notification.objects.filter(
            audience_type=NOTIFICATION_AUDIENCE_PUBLIC,
            notification_type=NOTIFICATION_TYPE_PUBLIC_ADVISORY,
            is_active=True,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gte=now))
        .filter(module__in=[NOTIFICATION_MODULE_TOURISM, NOTIFICATION_MODULE_GENERAL])
        .order_by("-created_at", "-id")
    )
    for advisory in advisories:
        notifications.append(
            {
                "id": f"advisory-{advisory.id}",
                "type": advisory.module or "info",
                "title": advisory.title,
                "message": advisory.message,
                "severity": advisory.severity,
                "created_at": advisory.created_at.isoformat(),
            }
        )

    return notifications


_SANITATION_NOTIFICATION_UNSET = object()


def build_mobile_sanitation_notifications(
    expiring_permits=_SANITATION_NOTIFICATION_UNSET,
    open_complaints=_SANITATION_NOTIFICATION_UNSET,
):
    today = timezone.localdate()
    now = timezone.now()

    if expiring_permits is _SANITATION_NOTIFICATION_UNSET:
        expiring_permits = SanitaryEstablishment.objects.filter(
            is_archived=False,
            permit_expiry_date__gte=today,
            permit_expiry_date__lte=today + timedelta(days=30),
        ).order_by("permit_expiry_date")[:3]

    if open_complaints is _SANITATION_NOTIFICATION_UNSET:
        open_complaints = SanitaryComplaint.objects.exclude(
            status__in=[COMPLAINT_STATUS_RESOLVED, COMPLAINT_STATUS_REJECTED]
        ).order_by("-reported_date", "-id")[:3]

    notifications = []

    advisories = (
        Notification.objects.filter(
            audience_type=NOTIFICATION_AUDIENCE_PUBLIC,
            notification_type=NOTIFICATION_TYPE_PUBLIC_ADVISORY,
            is_active=True,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gte=now))
        .filter(module__in=[NOTIFICATION_MODULE_SANITATION, NOTIFICATION_MODULE_GENERAL])
        .order_by("-created_at", "-id")
    )
    for advisory in advisories:
        notifications.append(
            {
                "id": f"advisory-{advisory.id}",
                "type": advisory.module or "info",
                "title": advisory.title,
                "message": advisory.message,
                "severity": advisory.severity,
                "created_at": advisory.created_at.isoformat(),
            }
        )

    for complaint in open_complaints:
        notifications.append(
            {
                "id": f"complaint-{complaint.complaint_id}",
                "type": "warning",
                "title": complaint.category,
                "message": f"{complaint.barangay} - {complaint.get_status_display()}",
            }
        )

    for establishment in expiring_permits:
        notifications.append(
            {
                "id": f"permit-{establishment.id}",
                "type": "permit",
                "title": "Permit expiring soon",
                "message": f"{establishment.business_name} expires on {establishment.permit_expiry_date}.",
            }
        )

    return notifications


def generate_household_code():
    today = timezone.localdate()
    prefix = f"HH-{today:%Y%m%d}"
    count = HouseholdSanitationRecord.objects.filter(
        household_code__startswith=prefix,
    ).count() + 1
    code = f"{prefix}-{count:04d}"
    while HouseholdSanitationRecord.objects.filter(household_code=code).exists():
        count += 1
        code = f"{prefix}-{count:04d}"
    return code


def household_status_from_payload(data):
    toilet_type = data.get("toilet_type")
    water_level = data.get("water_level")
    waste_disposal = data.get("waste_disposal")

    if toilet_type == "none" or waste_disposal in ["burned", "dumped"]:
        return "violation"

    if toilet_type == "pit_latrine" or water_level == "level_1":
        return "for_completion"

    return "good_standing"


def ensure_mobile_reference_data(include_barangays=False):
    if not getattr(settings, "USE_SEED_DATA", False):
        return

    if not Resort.objects.exists() or not Country.objects.exists():
        ensure_initial_reference_data()

    if include_barangays:
        ensure_mobile_barangays()


def ensure_mobile_barangays():
    if not getattr(settings, "USE_SEED_DATA", False):
        return

    if not Barangay.objects.exists():
        ensure_initial_barangays()


def normalize_mobile_lookup_code(value):
    text = str(value or "").strip()
    if not text:
        return ""

    try:
        payload = json.loads(text)
        if isinstance(payload, dict):
            for key in ["permit_number", "permitNumber", "code", "reference"]:
                candidate = str(payload.get(key) or "").strip()
                if candidate:
                    return candidate
    except (TypeError, ValueError):
        pass

    parsed = urlparse(text)
    if parsed.query:
        params = parse_qs(parsed.query)
        for key in ["permit_number", "permitNumber", "code", "reference", "q"]:
            if params.get(key):
                return unquote(params[key][0]).strip()

    for marker in ["permit_number=", "permitNumber=", "code=", "reference="]:
        if marker in text:
            return unquote(text.split(marker, 1)[1].split("&", 1)[0]).strip()

    return unquote(text).strip()


def normalize_mobile_visit_payload(data):
    data["survey_id"] = data.get("survey_id") or generate_survey_id()
    data["submitted_at"] = data.get("submitted_at") or timezone.now().isoformat()
    data["email"] = data.get("email") or ""
    data["consent_confirmed"] = data.get("consent_confirmed", True)

    first_name = (data.get("first_name") or "").strip()
    last_name = (data.get("last_name") or "").strip()
    full_name = (data.get("full_name") or data.get("name") or "").strip()

    if not first_name and not last_name and full_name:
        parts = full_name.split(" ")
        last_name = parts[-1] if len(parts) > 1 else ""
        first_name = " ".join(parts[:-1]) if len(parts) > 1 else parts[0]
    elif (first_name or last_name) and not full_name:
        full_name = f"{first_name} {last_name}".strip()

    data["first_name"] = first_name
    data["last_name"] = last_name
    data["full_name"] = full_name
    data["contact_number"] = data.get("contact_number") or data.get("contact") or ""
    data["arrival_date"] = (
        data.get("arrival_date")
        or data.get("date")
        or timezone.localdate().isoformat()
    )
    data["country_id"] = data.get("country_id") or default_reference_id(
        Country,
        name__iexact="Philippines",
    )
    # Only a Philippine record falls back to CALABARZON / Quezon. A foreign
    # record keeps the region and province it was sent, or none at all.
    if country_requires_location(data["country_id"]):
        data["region_id"] = data.get("region_id") or default_reference_id(
            Region,
            name__icontains="CALABARZON",
        )
        data["province_id"] = data.get("province_id") or default_reference_id(
            Province,
            name__iexact="Quezon",
        )
        data["country_of_origin"] = data.get("country_of_origin") or "Philippines"
    else:
        data["region_id"] = data.get("region_id") or None
        data["province_id"] = data.get("province_id") or None
        data["country_of_origin"] = data.get("country_of_origin") or ""
    data["itinerary_id"] = data.get("itinerary_id") or default_reference_id(Itinerary)
    data["resort_id"] = (
        data.get("resort_id")
        or data.get("destination_id")
        or default_reference_id(Resort)
    )
    data["travel_mode_id"] = data.get("travel_mode_id") or default_reference_id(
        TravelMode
    )
    data["boat_type_id"] = data.get("boat_type_id") or default_reference_id(BoatType)
    data["visit_purpose_id"] = data.get("visit_purpose_id") or default_reference_id(
        VisitPurpose
    )
    data["boat_capacity_fare"] = data.get("boat_capacity_fare") or ""
    data["parking_space"] = data.get("parking_space") or ""
    data["status"] = data.get("status") or "pending"

    normalize_mobile_counts(data)
    return data


def normalize_mobile_counts(data):
    foreigner_count = parse_mobile_int(data.get("foreigner_count"), 0)
    filipino_count = parse_mobile_int(data.get("filipino_count"), 0)
    maubanin_count = parse_mobile_int(data.get("maubanin_count"), 0)
    classification_total = foreigner_count + filipino_count
    total_visitors = parse_mobile_int(data.get("total_visitors"), classification_total)

    if total_visitors <= 0:
        total_visitors = classification_total or 1

    if classification_total <= 0:
        filipino_count = total_visitors
        foreigner_count = 0
        maubanin_count = 0
    elif not data.get("total_visitors"):
        total_visitors = classification_total
    elif classification_total != total_visitors:
        if foreigner_count + filipino_count + maubanin_count == total_visitors:
            filipino_count = filipino_count + maubanin_count
        else:
            filipino_count = max(0, total_visitors - foreigner_count)
        classification_total = foreigner_count + filipino_count

    total_male = parse_mobile_int(data.get("total_male"), 0)
    total_female = parse_mobile_int(data.get("total_female"), 0)

    if total_male + total_female <= 0:
        total_female = total_visitors
    elif total_male + total_female != total_visitors:
        total_female = max(0, total_visitors - total_male)

    age_0_7 = parse_mobile_int(data.get("age_0_7"), 0)
    age_8_59 = parse_mobile_int(data.get("age_8_59"), 0)
    age_60_above = parse_mobile_int(data.get("age_60_above"), 0)

    if age_0_7 + age_8_59 + age_60_above <= 0:
        age_8_59 = total_visitors
    elif age_0_7 + age_8_59 + age_60_above != total_visitors:
        age_8_59 = max(0, total_visitors - age_0_7 - age_60_above)

    data["foreigner_count"] = foreigner_count
    data["filipino_count"] = filipino_count
    data["maubanin_count"] = maubanin_count
    data["total_visitors"] = total_visitors
    data["total_male"] = total_male
    data["total_female"] = total_female
    data["special_group_count"] = parse_mobile_int(data.get("special_group_count"), 0)
    data["age_0_7"] = age_0_7
    data["age_8_59"] = age_8_59
    data["age_60_above"] = age_60_above


# The four lists an admin can retire. A default must never be a retired option.
RETIRABLE_OPTION_MODELS = (Itinerary, TravelMode, BoatType, VisitPurpose)


def default_reference_id(model, **filters):
    if model in RETIRABLE_OPTION_MODELS:
        # The first ACTIVE option, or nothing: with none active the caller gets
        # None and the serializer answers 400 "required", rather than a silent
        # guess that lands on a retired option.
        item = (
            model.objects.filter(is_active=True, **filters).order_by("id").first()
        )
        return item.pk if item else None

    item = model.objects.filter(**filters).first() if filters else None
    item = item or model.objects.first()
    return item.pk if item else None


def parse_mobile_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def feedback_status_from_rating(rating):
    rating = parse_mobile_int(rating, 5)

    if rating >= 4:
        return FeedbackEntry.STATUS_POSITIVE
    if rating <= 2:
        return FeedbackEntry.STATUS_NEGATIVE
    return FeedbackEntry.STATUS_NEUTRAL


def append_sanitation_feedback(message, data):
    notes = []
    cleanliness_rating = data.get("cleanliness_rating")
    safety_rating = data.get("safety_rating")
    sanitation_comment = data.get("sanitation_comment")

    if cleanliness_rating:
        notes.append(f"cleanliness rating {cleanliness_rating}/5")

    if safety_rating:
        notes.append(f"safety/comfort rating {safety_rating}/5")

    if sanitation_comment:
        notes.append(f"sanitation note: {sanitation_comment}")

    base_message = message.strip() or "No written comment."

    if not notes:
        return base_message

    return f"{base_message}\n\nCleanliness feedback: {'; '.join(notes)}"
