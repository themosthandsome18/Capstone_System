import math

from rest_framework import serializers
from rest_framework.exceptions import APIException
from django.contrib.auth.models import User
from django.db import router, transaction
from django.utils import timezone

from .services.requirements import (
    compute_inspection_status,
    current_requirement_catalogue,
    match_rows_to_catalogue,
)
from .services.inspection_rules import (
    carry_requirement_notes,
    catalogue_snapshot,
    check_against_current,
    current_inspection,
    ensure_finalized_is_current,
    lock_requirement_catalogue,
    reject_future_date,
    require_every_current_requirement,
    require_unchanged_catalogue,
)
from .services.upload import absolute_media_url, relative_media_url
from .services.establishment_archive import ensure_not_archived
from .services.enforcement import reinstate_suspension
from .location_serializers import SanitationLocationSerializer
from .models import (
    ActivityLog,
    Barangay,
    BoatType,
    Country,
    FeedbackEntry,
    Itinerary,
    Province,
    Region,
    Resort,
    TouristRecord,
    TravelMode,
    VisitPurpose,
    TOURIST_RECORD_COUNT_FIELDS,
    TOURIST_RECORD_REQUIRED_FIELDS,
    validate_tourist_record_values,
    SanitaryBusinessType,
    SanitaryRequirement,
    SanitaryEstablishment,
    SanitaryInspection,
    SanitaryInspectionChecklistItem,
    SanitaryPermitRenewal,
    SanitaryComplaint,
    complaint_coordinates_usable,
    HouseholdSanitationRecord,
    Notification,
    UserProfile,
)


RELATED_FIELD_API_NAMES = {
    "country": "country_id",
    "region": "region_id",
    "province": "province_id",
    "itinerary": "itinerary_id",
    "resort": "resort_id",
    "travel_mode": "travel_mode_id",
    "boat_type": "boat_type_id",
    "visit_purpose": "visit_purpose_id",
}


class UserProfileSerializer(serializers.ModelSerializer):
    role_label = serializers.CharField(source="get_role_display", read_only=True)

    class Meta:
        model = UserProfile
        fields = ["role", "role_label"]


class AuthUserSerializer(serializers.ModelSerializer):
    profile = UserProfileSerializer(read_only=True)
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "display_name",
            "is_superuser",
            "profile",
        ]

    def get_display_name(self, obj):
        return obj.get_full_name() or obj.username


class SanitaryStaffSerializer(serializers.ModelSerializer):
    """Staff / Inspector Accounts. Never carries a password or its hash.

    ``can_edit`` says whether the requesting account (``actor``/``access`` in the
    context) may change this account; the views enforce the same rule.
    ``is_sanitation_head``: office type and member of the "Sanitation head" group."""
    role = serializers.CharField(source="profile.role", read_only=True)
    role_label = serializers.CharField(source="profile.get_role_display", read_only=True)
    full_name = serializers.SerializerMethodField()
    sanitation_account_type = serializers.CharField(source="profile.sanitation_account_type", read_only=True)
    sanitation_account_type_label = serializers.CharField(
        source="profile.get_sanitation_account_type_display", read_only=True,
    )
    can_edit = serializers.SerializerMethodField()
    is_sanitation_head = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "is_active",
            "date_joined",
            "last_login",
            "role",
            "role_label",
            "sanitation_account_type",
            "sanitation_account_type_label",
            "is_sanitation_head",
            "can_edit",
        ]

    def get_full_name(self, obj):
        return obj.get_full_name() or obj.username

    def get_can_edit(self, obj):
        from api.services.staff_accounts import can_manage

        actor = self.context.get("actor")
        access = self.context.get("access")
        return bool(actor and access and can_manage(access, actor, obj, self.context.get("head_ids")))

    def get_is_sanitation_head(self, obj):
        # Office type AND the "Sanitation head" group; the group alone never counts.
        from api.services.staff_accounts import is_head

        return is_head(obj, self.context.get("head_ids"))


class ActivityLogSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source="get_action_display", read_only=True)
    module_label = serializers.CharField(source="get_module_display", read_only=True)
    user_display = serializers.SerializerMethodField()
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = ActivityLog
        fields = [
            "id",
            "username",
            "user_display",
            "module",
            "module_label",
            "action",
            "action_label",
            "record_type",
            "record_id",
            "record_label",
            "created_at",
        ]

    def get_user_display(self, obj):
        if not obj.user_id:
            return "Deleted user"

        return obj.user.get_full_name() or obj.user.username


class BarangaySerializer(serializers.ModelSerializer):
    class Meta:
        model = Barangay
        fields = [
            "id",
            "name",
            "municipality",
            "province",
            "display_order",
            "is_active",
        ]


class CountrySerializer(serializers.ModelSerializer):
    class Meta:
        model = Country
        fields = ["id", "name", "type"]


class NamedReferenceSerializer(serializers.ModelSerializer):
    class Meta:
        fields = ["id", "name"]


class RegionSerializer(NamedReferenceSerializer):
    class Meta(NamedReferenceSerializer.Meta):
        model = Region
        fields = ["id", "name", "code"]


class ProvinceSerializer(NamedReferenceSerializer):
    class Meta(NamedReferenceSerializer.Meta):
        model = Province
        fields = ["id", "name", "region_id", "code"]


# The retirable lists carry is_active (and an itinerary its stay_nights) for
# the WEB. The mobile payload is cut back to the old keys where it is built
# (services/tourism.py), so the app still gets exactly what it always read.
class ItinerarySerializer(NamedReferenceSerializer):
    class Meta(NamedReferenceSerializer.Meta):
        model = Itinerary
        fields = ["id", "name", "is_active", "stay_nights"]


class TravelModeSerializer(NamedReferenceSerializer):
    class Meta(NamedReferenceSerializer.Meta):
        model = TravelMode
        fields = ["id", "name", "is_active"]


class BoatTypeSerializer(NamedReferenceSerializer):
    class Meta(NamedReferenceSerializer.Meta):
        model = BoatType
        fields = ["id", "name", "requires_capacity_fare", "is_active"]


class VisitPurposeSerializer(NamedReferenceSerializer):
    class Meta(NamedReferenceSerializer.Meta):
        model = VisitPurpose
        fields = ["id", "name", "is_active"]


NAME_REQUIRED_MESSAGE = "A destination needs a name."


class DestinationNameField(serializers.CharField):
    """The name of a destination: written as typed (trimmed), READ cleaned.

    It used to be a SerializerMethodField, which is read-only: a rename was thrown away without a word, and a new destination was saved
    with NO name (and then shown as "Unnamed Destination"). A name is required, and a name of only spaces is none. What is READ is
    still cleaned for display (clean_resort_display_name), so an old record with no name reads "Unnamed Destination" as before.
    """

    default_error_messages = {
        "blank": NAME_REQUIRED_MESSAGE,
        "required": NAME_REQUIRED_MESSAGE,
        "null": NAME_REQUIRED_MESSAGE,
    }

    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 160)  # the column's length
        super().__init__(**kwargs)

    def to_representation(self, value):
        return clean_resort_display_name(value)


class StartingPriceField(serializers.DecimalField):
    """Pesos, optional. Empty text (or only spaces) is "not set": null, never 0. A negative number, more than two decimals or one too big for
    the column is a 400 with a plain message, never a 500."""

    label_text = "starting price"

    def __init__(self, **kwargs):
        label = self.label_text
        kwargs.setdefault("max_digits", 10)
        kwargs.setdefault("decimal_places", 2)
        kwargs.setdefault("min_value", 0)
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        kwargs.setdefault("error_messages", {
            "invalid": f"The {label} must be a number.",
            "min_value": f"The {label} cannot be below 0.",
            "max_decimal_places": f"The {label} can have at most 2 decimal places.",
            "max_digits": f"The {label} is too large.",
            "max_whole_digits": f"The {label} is too large.",
        })
        super().__init__(**kwargs)

    def run_validation(self, data=serializers.empty):
        if isinstance(data, str) and not data.strip():
            data = None
        return super().run_validation(data)


class PriceUpToField(StartingPriceField):
    """The top of a price range: the same parsing and the same 400s as the starting price, with its own words."""

    label_text = "highest price"


PRICE_NEEDS_START = "Set a starting price first."
PRICE_AT_LEAST_START = "Must be at least the starting price."


class ResortSerializer(serializers.ModelSerializer):
    """A destination. `is_placeholder` (a resort an import made up, not a place: see services/placeholder_resorts.py) is for the WEB only: it is
    in the answer when the context says include_placeholder, and the phone's answers do not carry it (it does nothing there, and a new key would
    move the bootstrap for nothing). It is never written by a client. It is cleared HERE, by the server, when an admin saves the resort with a
    coordinate that is not the one the import gave: that is "exact coordinates added"."""

    coordinates = serializers.SerializerMethodField()
    resort_name = DestinationNameField()
    # The three below are worked out, never written: people (not records) who arrived this month and this year, and the
    # reviews that count in the rating. A client that sends them is ignored; the rating is read-only too (the reviews set it).
    monthly_arrivals = serializers.SerializerMethodField()
    yearly_arrivals = serializers.SerializerMethodField()
    review_count = serializers.SerializerMethodField()
    starting_price = StartingPriceField()
    price_up_to = PriceUpToField()

    class Meta:
        model = Resort
        read_only_fields = ["tourism_rating", "is_placeholder"]
        fields = [
            "resort_id",
            "resort_name",
            "with_mayors_permit",
            "type",
            "location",
            "short_description",
            "tourism_rating",
            "access",
            "itinerary_ids",
            "image_key",
            "is_active",
            "is_placeholder",
            "monthly_arrivals",
            "yearly_arrivals",
            "review_count",
            "starting_price",
            "price_up_to",
            "latitude",
            "longitude",
            "coordinates",
            "images",
        ]

    def get_coordinates(self, obj):
        return {
            "lat": obj.latitude,
            "lng": obj.longitude,
        }

    def to_representation(self, instance):
        # The photos are stored as the storage gave them ("/media/..." on the local disk, a whole URL on S3). A client needs a whole
        # URL: the web page and the phone are not on the server's host. Done here, from the request, and only for a bare path.
        data = super().to_representation(instance)
        request = self.context.get("request")
        data["images"] = [absolute_media_url(url, request) for url in (data.get("images") or [])]
        if not self.context.get("include_placeholder"):
            data.pop("is_placeholder", None)  # the web's key: the phone's answers do not carry it
        return data

    def validate(self, attrs):
        # The range is checked against the EFFECTIVE pair: what this request sends, else what is stored (a partial PATCH sends one of them).
        attrs = super().validate(attrs)
        stored = self.instance
        start = attrs["starting_price"] if "starting_price" in attrs else getattr(stored, "starting_price", None)
        top = attrs["price_up_to"] if "price_up_to" in attrs else getattr(stored, "price_up_to", None)
        if top is not None:
            if start is None:
                raise serializers.ValidationError({"price_up_to": [PRICE_NEEDS_START]})
            if top < start:
                raise serializers.ValidationError({"price_up_to": [PRICE_AT_LEAST_START]})
        return attrs

    def update(self, instance, validated_data):
        from api.services.placeholder_resorts import has_placeholder_coordinates

        latitude = validated_data.get("latitude", instance.latitude)
        longitude = validated_data.get("longitude", instance.longitude)
        if instance.is_placeholder and not has_placeholder_coordinates(latitude, longitude):
            instance.is_placeholder = False  # the admin has said where the place is: it is a place now
        return super().update(instance, validated_data)

    def validate_images(self, value):
        # What comes back to be stored goes back to a path when it is a whole URL of this server's own media, so the database never
        # holds the host it was saved from.
        request = self.context.get("request")
        if not isinstance(value, list):
            return value
        return [relative_media_url(url, request) for url in value]

    def _figures(self, obj):
        # Annotated by the list that built this (services/destination_figures); worked out for the one object when it was not.
        if getattr(obj, "visitor_total", None) is None:
            from api.services.destination_figures import annotate_destination_figures

            obj = annotate_destination_figures(Resort.objects.filter(pk=obj.pk)).get()
        return obj

    def get_monthly_arrivals(self, obj):
        return self._figures(obj).visitor_total

    def get_yearly_arrivals(self, obj):
        return self._figures(obj).yearly_total

    def get_review_count(self, obj):
        return self._figures(obj).review_total


def clean_resort_display_name(name):
    cleaned = " ".join(str(name or "").split()).strip(" -/")
    while cleaned.endswith("(") or cleaned.endswith("["):
        cleaned = cleaned[:-1].rstrip()
    return cleaned or "Unnamed Destination"


class FeedbackEntrySerializer(serializers.ModelSerializer):
    destinationId = serializers.PrimaryKeyRelatedField(
        source="destination",
        queryset=Resort.objects.all(),
    )
    # Moderation state, for staff. READ-ONLY on purpose: this serializer also
    # takes the public POST of a review (AllowAny), and a client must never be
    # able to set these; only the hide / unhide actions do, from request.user.
    # The user is shown by name; the id of the user is not given.
    is_hidden = serializers.BooleanField(read_only=True)
    hidden_at = serializers.DateTimeField(read_only=True)
    hidden_by_display = serializers.SerializerMethodField()

    class Meta:
        model = FeedbackEntry
        fields = [
            "id",
            "destinationId",
            "reviewer",
            "rating",
            "status",
            "date",
            "title",
            "message",
            "reply",
            "photos",
            "is_hidden",
            "hidden_at",
            "hidden_by_display",
        ]

    def get_hidden_by_display(self, obj):
        if not obj.is_hidden:
            return None
        if not obj.hidden_by_id:
            return "Deleted user"
        return obj.hidden_by.get_full_name() or obj.hidden_by.username


class TouristRecordSerializer(serializers.ModelSerializer):
    survey_id = serializers.CharField(max_length=30, required=False)
    country_id = serializers.PrimaryKeyRelatedField(
        source="country",
        queryset=Country.objects.all(),
    )
    # Optional for a foreign country; validate() still requires both for the
    # Philippines (see validate_tourist_record_values).
    region_id = serializers.PrimaryKeyRelatedField(
        source="region",
        queryset=Region.objects.all(),
        allow_null=True,
        required=False,
    )
    province_id = serializers.PrimaryKeyRelatedField(
        source="province",
        queryset=Province.objects.all(),
        allow_null=True,
        required=False,
    )
    itinerary_id = serializers.PrimaryKeyRelatedField(
        source="itinerary",
        queryset=Itinerary.objects.all(),
    )
    resort_id = serializers.PrimaryKeyRelatedField(
        source="resort",
        queryset=Resort.objects.all(),
    )
    travel_mode_id = serializers.PrimaryKeyRelatedField(
        source="travel_mode",
        queryset=TravelMode.objects.all(),
    )
    boat_type_id = serializers.PrimaryKeyRelatedField(
        source="boat_type",
        queryset=BoatType.objects.all(),
    )
    visit_purpose_id = serializers.PrimaryKeyRelatedField(
        source="visit_purpose",
        queryset=VisitPurpose.objects.all(),
    )

    class Meta:
        model = TouristRecord
        fields = [
            "survey_id",
            "submitted_at",
            "email",
            "consent_confirmed",
            "first_name",
            "last_name",
            "full_name",
            "contact_number",
            "country_id",
            "region_id",
            "province_id",
            "country_of_origin",
            "foreigner_count",
            "filipino_count",
            "maubanin_count",
            "total_visitors",
            "total_male",
            "total_female",
            "special_group_count",
            "age_0_7",
            "age_8_59",
            "age_60_above",
            "discounted_count",
            "arrival_date",
            "itinerary_id",
            "resort_id",
            "travel_mode_id",
            "boat_type_id",
            "boat_capacity_fare",
            "parking_space",
            "visit_purpose_id",
            "status",
            "created_at",
        ]

    def validate(self, attrs):
        if self.instance:
            attrs["survey_id"] = self.instance.survey_id

        if not self.instance and not attrs.get("total_visitors"):
            attrs["total_visitors"] = (
                attrs.get("foreigner_count", 0)
                + attrs.get("filipino_count", 0)
            )

        values = self._merged_validation_values(attrs)
        errors = validate_tourist_record_values(values)
        if errors:
            raise serializers.ValidationError(self._api_error_keys(errors))

        return attrs

    def _merged_validation_values(self, attrs):
        values = {}

        for field in TOURIST_RECORD_REQUIRED_FIELDS:
            if field in RELATED_FIELD_API_NAMES:
                if field in attrs:
                    values[field] = attrs[field]
                elif self.instance:
                    values[field] = getattr(self.instance, f"{field}_id")
                else:
                    values[field] = None
            elif field in attrs:
                values[field] = attrs[field]
            elif self.instance:
                values[field] = getattr(self.instance, field)
            else:
                values[field] = None

        for field in TOURIST_RECORD_COUNT_FIELDS:
            if field in attrs:
                values[field] = attrs[field]
            elif self.instance:
                values[field] = getattr(self.instance, field)
            else:
                values[field] = 0

        return values

    def _api_error_keys(self, errors):
        return {
            RELATED_FIELD_API_NAMES.get(field, field): messages
            for field, messages in errors.items()
        }


# What PATCH /api/tourist-records/<id>/ may change, by the names the API uses (the ones of TouristRecordSerializer): the whole head count, the
# Length of Stay, the resort, the Boat Capacity and Fare (a tier is chosen by the head count, so it must be changeable with it), and the status (the
# quick Arrived / Cancelled switch of Record Management uses it). Everything else about a record
# (the name, the email, the contact, the country and place, the arrival date, the boat, the purpose) is the tourist's, and is refused.
TOURIST_RECORD_EDITABLE_FIELDS = (
    "foreigner_count",
    "filipino_count",
    "maubanin_count",
    "total_visitors",
    "total_male",
    "total_female",
    "age_0_7",
    "age_8_59",
    "age_60_above",
    "special_group_count",
    "discounted_count",
    "itinerary_id",
    "resort_id",
    "boat_capacity_fare",
    "status",
)


# Of those, what an ARCHIVED record may not change: the head count, the Length of Stay, the resort and the Boat Capacity and Fare. Its status may still be
# (see tourist_record_detail).
TOURIST_RECORD_EDIT_ONLY_FIELDS = tuple(name for name in TOURIST_RECORD_EDITABLE_FIELDS if name != "status")


class TouristRecordEditSerializer(TouristRecordSerializer):
    """The serializer of PATCH on one record. It is TouristRecordSerializer (so the head count is still checked: the total must equal each of its
    splits, and so on) with two differences:

    * A field that is not in TOURIST_RECORD_EDITABLE_FIELDS is REFUSED with a 400 that names it, even when the value is the one the record already
      has. It is never ignored: a caller that sends it is wrong, and should hear it at once.
    * A discounted count above the head count says so in words that fit an edit. It is never lowered for the person: the fee follows
      discounted_count, and a fee must not change without someone having said so.

    POST (a new record) does not use this class, and keeps every field.
    """

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            refused = [name for name in data.keys() if name not in TOURIST_RECORD_EDITABLE_FIELDS]
            if refused:
                allowed = ", ".join(TOURIST_RECORD_EDITABLE_FIELDS)
                raise serializers.ValidationError(
                    {
                        name: [f"This field cannot be changed here. A record may only change: {allowed}."]
                        for name in refused
                    }
                )
        return super().to_internal_value(data)

    def _api_error_keys(self, errors):
        keys = super()._api_error_keys(errors)
        if "discounted_count" in keys and self._discounted_is_above_total():
            values = self._values_checked
            keys["discounted_count"] = [
                f"The discounted count ({values['discounted_count']}) cannot be greater than the number of visitors ({values['total_visitors']}). "
                "Lower the discounted count in the same change: it is not changed for you, because the fee follows it."
            ]
        return keys

    def _merged_validation_values(self, attrs):
        self._values_checked = super()._merged_validation_values(attrs)
        return self._values_checked

    def _discounted_is_above_total(self):
        values = getattr(self, "_values_checked", {})
        try:
            return int(values.get("discounted_count") or 0) > int(values.get("total_visitors") or 0)
        except (TypeError, ValueError):
            return False


# ============================================================
# SANITATION MODULE SERIALIZERS
# Business / Permit Side
# ============================================================


class SanitaryRequirementSerializer(serializers.ModelSerializer):
    business_type_name = serializers.CharField(
        source="business_type.name",
        read_only=True,
    )

    class Meta:
        model = SanitaryRequirement
        fields = [
            "id",
            "business_type",
            "business_type_name",
            "permit_size",
            "requirement_name",
            "is_required",
        ]


class SanitaryBusinessTypeSerializer(serializers.ModelSerializer):
    requirements = SanitaryRequirementSerializer(many=True, read_only=True)

    class Meta:
        model = SanitaryBusinessType
        fields = [
            "id",
            "name",
            "inspection_frequency",
            "description",
            "requirements",
        ]


ENFORCEMENT_COMPLIANCE_NOTE_MAX = 150


class SanitaryEnforcementComplianceSerializer(serializers.Serializer):
    expected_previous_stage = serializers.ChoiceField(
        choices=["", "warning", "nov_1", "nov_2", "nov_3", "suspension"],
        allow_blank=True,
    )
    note = serializers.CharField(max_length=ENFORCEMENT_COMPLIANCE_NOTE_MAX)

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unexpected = set(data) - set(self.fields)
            if unexpected:
                raise serializers.ValidationError({
                    key: "This field is not accepted." for key in unexpected
                })
        return super().to_internal_value(data)

    def validate_note(self, value):
        return " ".join(value.split())


class SanitaryEnforcementIssuanceSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=[
        "warning", "nov_1", "nov_2", "nov_3", "suspension",
    ])
    expected_previous_stage = serializers.ChoiceField(
        choices=["", "warning", "nov_1", "nov_2", "nov_3", "suspension"],
        allow_blank=True,
    )

    def to_internal_value(self, data):
        unexpected = set(data) - set(self.fields)
        if unexpected:
            raise serializers.ValidationError({
                key: "This field is not accepted." for key in unexpected
            })
        return super().to_internal_value(data)


class SanitaryEstablishmentSerializer(SanitationLocationSerializer):
    enforcement_stage = serializers.CharField(read_only=True)
    enforcement_stage_label = serializers.CharField(
        source="get_enforcement_stage_display", read_only=True,
    )
    business_type_name = serializers.CharField(
        source="business_type.name",
        read_only=True,
    )
    inspection_frequency = serializers.CharField(read_only=True)
    compliance_status_label = serializers.CharField(
        source="get_compliance_status_display",
        read_only=True,
    )
    permit_status_label = serializers.CharField(
        source="get_permit_status_display",
        read_only=True,
    )
    permit_size_label = serializers.CharField(
        source="get_permit_size_display",
        read_only=True,
    )
    account_username = serializers.CharField(
        source="user.username",
        read_only=True,
        allow_null=True,
        default=None,
    )
    is_account_linked = serializers.SerializerMethodField()
    # When the current Owner's Slip was printed, and by whom; never the hash.
    tracking_code_issued_by_name = serializers.SerializerMethodField()
    coordinates = serializers.SerializerMethodField()
    risk_score = serializers.SerializerMethodField()
    risk_level = serializers.SerializerMethodField()
    open_complaints = serializers.SerializerMethodField()
    # Archive (read-only here; written only by the archive / unarchive endpoints).
    archived_by_name = serializers.SerializerMethodField()
    # Only used when an edit lifts a Suspension; recorded in the Activity Log, never stored here.
    reinstatement_reason = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=ENFORCEMENT_COMPLIANCE_NOTE_MAX,
    )

    class Meta:
        model = SanitaryEstablishment
        fields = [
            "id",
            "business_name",
            "owner_name",
            "business_type",
            "business_type_name",
            "inspection_frequency",
            "permit_size",
            "permit_size_label",
            "barangay",
            "sitio",
            "address",
            "contact_number",
            "has_permit",
            "permit_number",
            "permit_issued_date",
            "permit_expiry_date",
            "compliance_status",
            "compliance_status_label",
            "permit_status",
            "permit_status_label",
            "enforcement_stage",
            "enforcement_stage_label",
            "reinstatement_reason",
            "latitude",
            "longitude",
            "coordinates",
            "location_source",
            "location_accuracy_m",
            "location_captured_at",
            "location_reported_mock",
            "location_capture",
            "sitio_reference",
            "sitio_source",
            "risk_score",
            "risk_level",
            "open_complaints",
            "remarks",
            "account_username",
            "is_account_linked",
            "tracking_code_issued_at",
            "tracking_code_issued_by_name",
            "is_archived",
            "archived_at",
            "archived_by_name",
            "archive_reason",
            "created_at",
            "updated_at",
        ]
        # Ignore legacy form inputs, just as inspection status inputs are ignored.
        # Only finalized inspections synchronize this server-owned value.
        read_only_fields = ["tracking_code_issued_at", "compliance_status"]

    def to_internal_value(self, data):
        # DRF normally ignores read-only input. Reject it explicitly so callers
        # cannot mistake a successful general update for an enforcement action.
        if "enforcement_stage" in data:
            raise serializers.ValidationError({
                "enforcement_stage": "Enforcement-stage writes are not enabled.",
            })
        return super().to_internal_value(data)

    def create(self, validated_data):
        validated_data.pop("reinstatement_reason", None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        # Validate against the locked row, including when issuance completed
        # after the endpoint first loaded this establishment.
        reason = validated_data.pop("reinstatement_reason", "")
        using = instance._state.db
        with transaction.atomic(using=using):
            current = SanitaryEstablishment.objects.using(using).select_for_update().get(pk=instance.pk)
            ensure_not_archived(current)
            if (current.enforcement_stage == "suspension"
                    and "permit_status" in validated_data
                    and validated_data["permit_status"] != "suspended"):
                # Any refusal here rejects the whole save.
                reinstate_suspension(current, self.context.get("actor"),
                                     validated_data["permit_status"], reason)
            return super().update(current, validated_data)

    def get_archived_by_name(self, obj):
        if not obj.archived_by_id:
            return ""
        user = obj.archived_by
        return user.get_full_name().strip() or user.username

    def get_tracking_code_issued_by_name(self, obj):
        user = obj.tracking_code_issued_by
        if user is None:
            return ""
        return user.get_full_name().strip() or user.username

    def validate_permit_number(self, value):
        # Owners claim an establishment by permit number, so two records must
        # never share one. Blank means "no permit" and may repeat.
        value = (value or "").strip()
        if not value:
            return value

        duplicates = SanitaryEstablishment.objects.filter(permit_number__iexact=value)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(
                f'Sanitary permit number "{value}" is already recorded for another establishment.'
            )
        return value

    def get_is_account_linked(self, obj):
        return bool(getattr(obj, "user_id", None))

    def get_coordinates(self, obj):
        return {
            "lat": obj.latitude,
            "lng": obj.longitude,
        }

    def get_open_complaints(self, obj):
        cached_count = getattr(obj, "_serializer_open_complaints_count", None)
        if cached_count is not None:
            return cached_count

        annotated_count = getattr(obj, "open_complaints_count", None)
        if annotated_count is not None:
            count = annotated_count
        else:
            prefetched_complaints = getattr(obj, "_prefetched_objects_cache", {}).get(
                "complaints"
            )
            if prefetched_complaints is not None:
                count = sum(
                    1
                    for complaint in prefetched_complaints
                    if complaint.status not in ["resolved", "rejected"]
                )
            else:
                count = obj.complaints.exclude(
                    status__in=["resolved", "rejected"]
                ).count()

        obj._serializer_open_complaints_count = count
        return count

    def get_risk_score(self, obj):
        score = 0

        if obj.compliance_status == "violation":
            score += 40
        elif obj.compliance_status == "for_completion":
            score += 25
        elif obj.compliance_status == "upcoming":
            score += 10

        if obj.permit_status in ["suspended", "no_permit"]:
            score += 30
        elif obj.permit_status == "renewal_due":
            score += 15

        if not obj.has_permit:
            score += 25

        score += min(self.get_open_complaints(obj) * 15, 45)
        return min(score, 100)

    def get_risk_level(self, obj):
        score = self.get_risk_score(obj)

        if score >= 70:
            return "High Risk"
        if score >= 35:
            return "Medium Risk"
        return "Low Risk"


class SanitaryInspectionChecklistItemSerializer(serializers.ModelSerializer):
    # Writable row identity is used only when retaining a saved draft snapshot.
    id = serializers.IntegerField(required=False, min_value=1)
    requirement_name = serializers.CharField(max_length=180, trim_whitespace=False)
    notes = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)

    class Meta:
        model = SanitaryInspectionChecklistItem
        fields = [
            "id",
            "requirement_name",
            "is_complied",
            "notes",
        ]


class SanitaryInspectionSerializer(serializers.ModelSerializer):
    finalized_at = serializers.DateTimeField(read_only=True, allow_null=True, format="iso-8601")
    base_inspection_id = serializers.IntegerField(read_only=True, allow_null=True)
    establishment_name = serializers.CharField(
        source="establishment.business_name",
        read_only=True,
    )
    establishment_address = serializers.CharField(
        source="establishment.address",
        read_only=True,
    )
    business_type_name = serializers.CharField(
        source="establishment.business_type.name",
        read_only=True,
    )
    permit_size = serializers.CharField(
        source="establishment.permit_size",
        read_only=True,
    )
    barangay = serializers.CharField(
        source="establishment.barangay",
        read_only=True,
    )
    status_after_inspection_label = serializers.CharField(
        source="get_status_after_inspection_display",
        read_only=True,
    )
    checklist_items = SanitaryInspectionChecklistItemSerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = SanitaryInspection
        fields = [
            "id",
            "establishment",
            "establishment_name",
            "establishment_address",
            "business_type_name",
            "permit_size",
            "barangay",
            "inspector_name",
            "inspection_date",
            "next_due_date",
            "findings",
            "remarks",
            "status_after_inspection",
            "status_after_inspection_label",
            "photo_documentation",
            "is_draft",
            "checklist_items",
            "created_at",
            "updated_at",
            "finalized_at",
            "base_inspection_id",
            "base_inspection_known_empty",
            "expected_requirement_catalogue",
        ]


class SanitaryPermitRenewalSerializer(serializers.ModelSerializer):
    establishment_name = serializers.CharField(
        source="establishment.business_name",
        read_only=True,
    )
    owner_name = serializers.CharField(
        source="establishment.owner_name",
        read_only=True,
    )
    business_type_name = serializers.CharField(
        source="establishment.business_type.name",
        read_only=True,
    )
    business_type_id = serializers.IntegerField(
        source="establishment.business_type.id",
        read_only=True,
    )
    permit_size = serializers.CharField(
        source="establishment.permit_size",
        read_only=True,
    )
    permit_size_label = serializers.CharField(
        source="establishment.get_permit_size_display",
        read_only=True,
    )
    barangay = serializers.CharField(source="establishment.barangay", read_only=True)
    # Additive: renewals of an archived establishment stay listed (history) but are frozen.
    establishment_is_archived = serializers.BooleanField(source="establishment.is_archived", read_only=True)
    stage_label = serializers.CharField(source="get_stage_display", read_only=True)
    payment_status_label = serializers.CharField(
        source="get_payment_status_display",
        read_only=True,
    )

    class Meta:
        model = SanitaryPermitRenewal
        fields = [
            "id",
            "renewal_id",
            "establishment",
            "establishment_is_archived",
            "establishment_name",
            "owner_name",
            "business_type_name",
            "business_type_id",
            "permit_size",
            "permit_size_label",
            "barangay",
            "permit_number",
            "permit_type",
            "expiration_date",
            "stage",
            "stage_label",
            "progress",
            "renewal_fee",
            "payment_status",
            "payment_status_label",
            "submitted_requirements",
            "inspection_status",
            "photo_documentation",
            "remarks",
            "released_at",
            "created_at",
            "updated_at",
        ]

    def update(self, instance, validated_data):
        # A partial renewal edit must not write stale, omitted financial values.
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=[*validated_data, "updated_at"])
        return instance


def validate_complaint_location(data):
    supplied = [key in data for key in ("latitude", "longitude")]
    if not any(supplied):
        return data
    if not all(supplied):
        raise serializers.ValidationError({"coordinates": "Supply both latitude and longitude, or omit both."})
    lat, lng = data["latitude"], data["longitude"]
    if lat is None and lng is None:
        return data
    if lat is None or lng is None:
        raise serializers.ValidationError({"coordinates": "A complete coordinate pair is required."})
    if not math.isfinite(lat) or not math.isfinite(lng):
        raise serializers.ValidationError({"coordinates": "Finite coordinates are required."})
    if (abs(lat) < 0.001) != (abs(lng) < 0.001):
        raise serializers.ValidationError({"coordinates": "A partial or placeholder coordinate pair is not a report location."})
    return data


class PublicSanitaryComplaintSubmissionSerializer(serializers.Serializer):
    """Only resident-supplied data; never use the staff serializer for input."""

    complainant_name = serializers.CharField(max_length=160, error_messages={
        "required": "Please enter your name.", "blank": "Please enter your name.",
    })
    contact_number = serializers.CharField(max_length=60, error_messages={
        "required": "Please enter a valid mobile number (e.g. 09171234567).",
        "blank": "Please enter a valid mobile number (e.g. 09171234567).",
    })
    category = serializers.CharField(max_length=120)
    barangay = serializers.CharField(max_length=120, error_messages={
        "required": "Please choose a Mauban barangay from the list.",
        "blank": "Please choose a Mauban barangay from the list.",
    })
    location_address = serializers.CharField(max_length=255, error_messages={
        "required": "Please enter the location or address of the problem.",
        "blank": "Please enter the location or address of the problem.",
    })
    description = serializers.CharField()
    client_submission_id = serializers.CharField(max_length=64, required=False, allow_blank=True)
    latitude = serializers.FloatField(required=False, allow_null=True, min_value=-90, max_value=90)
    longitude = serializers.FloatField(required=False, allow_null=True, min_value=-180, max_value=180)

    def to_internal_value(self, data):
        from collections.abc import Mapping
        if not isinstance(data, Mapping):
            raise serializers.ValidationError({"non_field_errors": ["Expected a JSON object or form fields."]})
        aliases = {"complainant_name": ("full_name", "name"),
                   "contact_number": ("contact",), "description": ("message",)}
        # Installed mobile clients send priority and old drafts may carry anonymous
        # flags. These are accepted but ignored, never used to set model fields.
        ignored = {"priority", "urgency", "is_anonymous", "anonymous"}
        allowed = set(self.fields) | ignored | {alias for values in aliases.values() for alias in values}
        unexpected = set(data) - allowed
        if unexpected:
            raise serializers.ValidationError({
                key: ["This field is not allowed in a public submission."]
                for key in sorted(unexpected)
            })
        values = {key: data[key] for key in self.fields if key in data}
        for key, alternatives in aliases.items():
            if not values.get(key):
                for alias in alternatives:
                    if data.get(alias):
                        values[key] = data[alias]
                        break
        for key in ("latitude", "longitude"):
            if isinstance(values.get(key), bool):
                raise serializers.ValidationError({key: "A numeric coordinate is required, not a boolean."})
            if values.get(key) in ("", "null", "undefined"):
                values[key] = None
        return super().to_internal_value(values)

    def validate(self, data):
        return validate_complaint_location(data)

    def validate_contact_number(self, value):
        from .services.public_reporting import normalize_contact
        value = normalize_contact(value)
        import re
        if not re.fullmatch(r"09\d{9}", value):
            raise serializers.ValidationError("Please enter a valid mobile number (e.g. 09171234567).")
        return value

    def validate_location_address(self, value):
        return " ".join(value.split())

    def validate_category(self, value):
        from .services.sanitation import community_report_category
        known = community_report_category(value)
        if known is None:
            raise serializers.ValidationError("Please choose a category from the list.")
        return known[0]

    def validate_barangay(self, value):
        wanted = " ".join(value.split()).lower()
        for name in Barangay.objects.filter(is_active=True).values_list("name", flat=True):
            if " ".join(name.split()).lower() == wanted:
                return name
        raise serializers.ValidationError("Please choose a Mauban barangay from the list.")


class SanitaryComplaintSerializer(serializers.ModelSerializer):
    location_source = serializers.CharField(read_only=True)
    map_location_eligible = serializers.BooleanField(read_only=True)
    latitude = serializers.FloatField(required=False, allow_null=True, min_value=-90, max_value=90)
    longitude = serializers.FloatField(required=False, allow_null=True, min_value=-180, max_value=180)

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            protected = {"location_source", "map_location_eligible"}.intersection(data.keys())
            if protected:
                raise serializers.ValidationError({key: "This field is server-controlled." for key in protected})
            for key in ("latitude", "longitude"):
                if isinstance(data.get(key), bool):
                    raise serializers.ValidationError({key: "A numeric coordinate is required, not a boolean."})
        return super().to_internal_value(data)

    def validate(self, attrs):
        return validate_complaint_location(attrs)

    def _location_origin(self, attrs):
        if not complaint_coordinates_usable(attrs.get("latitude"), attrs.get("longitude")):
            return "unknown"  # The model labels an actual generated fallback.
        return ("reporter_provided" if self.context.get("complaint_location_origin") == "reporter_provided"
                else "staff_provided")

    def create(self, validated_data):
        validated_data["location_source"] = self._location_origin(validated_data)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if "latitude" in validated_data and (validated_data["latitude"], validated_data["longitude"]) != (
                instance.latitude, instance.longitude):
            validated_data["location_source"] = self._location_origin(validated_data)
        return super().update(instance, validated_data)

    establishment_name = serializers.CharField(
        source="establishment.business_name",
        read_only=True,
    )
    business_type_name = serializers.CharField(
        source="establishment.business_type.name",
        read_only=True,
    )
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    priority_label = serializers.CharField(
        source="get_priority_display",
        read_only=True,
    )
    reported_time = serializers.SerializerMethodField()
    reported_time_12h = serializers.SerializerMethodField()
    photo_documentation = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
    )

    def get_reported_time(self, obj):
        if obj.created_at:
            from django.utils import timezone
            local_dt = timezone.localtime(obj.created_at)
            return local_dt.strftime("%H:%M")
        return "09:00"

    def get_reported_time_12h(self, obj):
        if obj.created_at:
            from django.utils import timezone
            local_dt = timezone.localtime(obj.created_at)
            return local_dt.strftime("%I:%M %p").lstrip("0")
        return "9:00 AM"

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # PostgreSQL can contain legacy NaN/Infinity values. Do not render
        # non-JSON numbers or promote them to eligible map locations.
        for key in ("latitude", "longitude"):
            if data[key] is not None and not math.isfinite(data[key]):
                data[key] = None
        raw = data.get("photo_documentation") or ""
        if raw.strip():
            request = self.context.get("request")
            urls = [u.strip() for u in raw.split(",") if u.strip()]
            if request is not None:
                urls = [
                    u if u.startswith("http") else request.build_absolute_uri(u)
                    for u in urls
                ]
            data["photo_documentation"] = ",".join(urls)
        return data

    class Meta:
        model = SanitaryComplaint
        fields = [
            "id",
            "complaint_id",
            "establishment",
            "establishment_name",
            "business_type_name",
            "complainant_name",
            "contact_number",
            "category",
            "barangay",
            "location_address",
            "reported_date",
            "status",
            "status_label",
            "priority",
            "priority_label",
            "description",
            "photo_documentation",
            "latitude",
            "longitude",
            "location_source",
            "map_location_eligible",
            "assigned_inspector",
            "inspection_scheduled_date",
            "inspection_scheduled_time",
            "inspection_schedule_note",
            "inspection_notify_reporter",
            "action_taken",
            "resolved_date",
            "reported_time",
            "reported_time_12h",
            "created_at",
            "updated_at",
        ]


class SanitaryInspectionCreateSerializer(serializers.ModelSerializer):
    checklist_items = SanitaryInspectionChecklistItemSerializer(
        many=True,
        required=False,
    )
    # The current inspection the form was pre-filled from; null when there was none.
    # Optional until R1: a client that omits it keeps the earlier behaviour.
    base_inspection_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        write_only=True,
    )
    # Create only. True: the client showed the previous requirement notes, so a blank note was
    # removed on purpose. Absent or false (older apps): a blank note is carried forward.
    notes_prefilled = serializers.BooleanField(required=False, write_only=True)

    class Meta:
        model = SanitaryInspection
        fields = [
            "id",
            "establishment",
            "inspector_name",
            "inspection_date",
            "next_due_date",
            "findings",
            "remarks",
            "status_after_inspection",
            "photo_documentation",
            "is_draft",
            "checklist_items",
            "notes_prefilled",
            "base_inspection_id",
            "base_inspection_known_empty",
            "expected_requirement_catalogue",
        ]
        # Computed from the checklist. A status sent by any client is ignored.
        read_only_fields = ["status_after_inspection", "base_inspection_known_empty",
                            "expected_requirement_catalogue"]
        # Recorded observations retain exact text; omission/blank/null semantics
        # continue to come from the model fields.
        extra_kwargs = {
            "findings": {"trim_whitespace": False},
            "remarks": {"trim_whitespace": False},
        }

    def validate_establishment(self, value):
        # The first field validated: lock and re-read the establishment before the
        # catalogue is checked and before any inspection row is written.
        lock_requirement_catalogue()
        establishment = SanitaryEstablishment.objects.select_for_update().get(pk=value.pk)
        # No new inspection (or draft moved) onto an archived establishment: 409, nothing written.
        ensure_not_archived(establishment)
        return establishment

    def _retain_draft_rows(self, items, saved):
        by_id = {row.pk: row for row in saved}
        by_name = {}
        for row in saved:
            by_name.setdefault(row.requirement_name, []).append(row)
        retained = set()
        for item in items:
            row_id = item.get("id")
            row = by_id.get(row_id) if row_id is not None else None
            if row_id is not None and row is None:
                raise serializers.ValidationError({"checklist_items": "Unknown saved checklist row. Reload this draft."})
            if row_id is None:
                matches = by_name.get(item["requirement_name"], [])
                if len(matches) > 1:
                    raise serializers.ValidationError({"checklist_items": "Repeated saved names require row IDs. Reload this draft."})
                row = matches[0] if matches else None
            if row is not None:
                if row.pk in retained or item["requirement_name"] != row.requirement_name:
                    raise serializers.ValidationError({"checklist_items": "Saved rows cannot be renamed or repeated. Reload this draft."})
                retained.add(row.pk)
                item["id"] = row.pk
            else:
                item["requirement_name"] = item["requirement_name"].strip()
        if retained != set(by_id):
            raise serializers.ValidationError({"checklist_items": (
                "Saved checklist rows cannot be omitted. Reload this draft; its historical evidence must be retained."
            )})

    def _check_dates_and_base(self, attrs, establishment, finalizing_now):
        """SAN-28 B5. Under the establishment lock (validate_establishment or the detail view)."""
        inspection_date = attrs.get("inspection_date", getattr(self.instance, "inspection_date", None))
        if inspection_date is not None and (
            self.instance is None or "inspection_date" in attrs or finalizing_now
        ):
            reject_future_date(inspection_date)

        base_sent = "base_inspection_id" in attrs
        base_id = attrs.pop("base_inspection_id", None)
        self._store_base = self.instance is None
        self._base_id = base_id
        self._known_empty = False
        if establishment is None:
            return False
        if self.instance is not None:
            stored = self.instance.base_inspection_id
            known = stored is not None or self.instance.base_inspection_known_empty
            captured = known or self.instance.expected_requirement_catalogue is not None
            if establishment.pk != self.instance.establishment_id and captured:
                raise serializers.ValidationError({"establishment": "A captured draft cannot be reassigned. Record a new inspection."})
            if base_sent and (not known or base_id != stored):
                raise serializers.ValidationError({"base_inspection_id": "Draft provenance cannot be cleared or rebased. Record a new inspection."})
            if finalizing_now:
                check_against_current(establishment, inspection_date, known, stored)
            # A captured catalogue proves what was presented, independently of
            # missing/unchecked rows (B4c). Legacy FK-only drafts retain coverage.
            return known and self.instance.expected_requirement_catalogue is None
        current = current_inspection(establishment)
        if not finalizing_now and base_sent and base_id is not None and not SanitaryInspection.objects.filter(
            pk=base_id, establishment=establishment, is_draft=False
        ).exists():
            raise serializers.ValidationError({"base_inspection_id": "Not a finalized inspection of this establishment."})
        if base_sent and base_id != (current.pk if current else None):
            from .services.inspection_rules import InspectionStateChanged
            raise InspectionStateChanged(current)
        if finalizing_now:
            check_against_current(establishment, inspection_date, base_sent, base_id)
        else:
            # Every new draft captures reality under the establishment lock, even
            # when an old client omitted the base. Existing drafts never do this.
            self._base_id = current.pk if current else None
            self._known_empty = current is None
        return base_sent if finalizing_now else False

    def validate(self, attrs):
        is_draft = attrs.get(
            "is_draft",
            getattr(self.instance, "is_draft", False),
        )
        finalizing = self.instance is not None and self.instance.is_draft and not is_draft
        finalizing_now = not is_draft and (self.instance is None or finalizing)

        establishment = attrs.get("establishment", getattr(self.instance, "establishment", None))
        self._retaining_draft = self.instance is not None and self.instance.is_draft
        saved = list(self.instance.checklist_items.order_by("id")) if self._retaining_draft else []
        # Read once per request: validation and the status use this same list.
        self._catalogue = []
        if establishment is not None:
            catalogue = list(current_requirement_catalogue(establishment))
            self._catalogue_snapshot = catalogue_snapshot(establishment, catalogue)
            self._catalogue = [row.requirement_name for row in catalogue]
            if finalizing_now and not self._catalogue:
                from .services.requirements import RequirementsNotConfigured
                raise RequirementsNotConfigured(establishment)
        needs_every_requirement = self._check_dates_and_base(attrs, establishment, finalizing_now)
        if finalizing_now and self.instance is not None:
            require_unchanged_catalogue(self.instance.expected_requirement_catalogue,
                                       self._catalogue_snapshot)
        if "checklist_items" in attrs:
            if self._retaining_draft:
                self._retain_draft_rows(attrs["checklist_items"], saved)
            else:
                for item in attrs["checklist_items"]:
                    if "id" in item:
                        raise serializers.ValidationError({"checklist_items": "Row IDs are only accepted for saved drafts."})
                    item["requirement_name"] = item["requirement_name"].strip()
        # Metadata-only edits preserve recorded historical evidence. Revalidate
        # any evidence/classification change and every draft finalization.
        needs_evidence_check = (
            self.instance is None
            or "checklist_items" in attrs
            or (establishment and establishment.pk != self.instance.establishment_id)
            or is_draft != self.instance.is_draft
        )
        if establishment is not None and needs_evidence_check:
            applicable = list(self._catalogue)  # A copy: retired draft rows are added below.
            if self._retaining_draft and establishment.pk == self.instance.establishment_id:
                # Existing evidence remains valid for its original visit. This
                # does not permit inventing another retired name or extra copy:
                # only the saved rows the catalogue does not already cover are added.
                retired = match_rows_to_catalogue(
                    applicable, [(row.requirement_name,) for row in saved]
                ).unmatched
                applicable += [name for (name,) in retired]
            items = attrs.get("checklist_items")
            if items is None:
                items = (list(self.instance.checklist_items.values("requirement_name"))
                         if self.instance is not None else [])
            observed = [(item["requirement_name"],) for item in items]
            if needs_every_requirement:
                require_every_current_requirement(establishment, self._catalogue, observed)
            if match_rows_to_catalogue(applicable, observed).unmatched:
                raise serializers.ValidationError({"checklist_items": (
                    "Observations contain unknown, inapplicable or excess duplicate requirements. "
                    "Reload requirements for this establishment and permit size."
                )})
            if not is_draft and applicable and not observed:
                raise serializers.ValidationError({"checklist_items": (
                    "Record at least one applicable requirements observation before finalizing."
                )})
            # No required-item coverage: an item without a row counts as unchecked.

        return attrs

    def _store_computed_status(self, inspection):
        # From the saved rows, so an omitted tick means exactly what was stored.
        rows = inspection.checklist_items.order_by("id").values_list("requirement_name", "is_complied")
        inspection.status_after_inspection = compute_inspection_status(self._catalogue, rows)
        inspection.save(update_fields=["status_after_inspection"])

    def create(self, validated_data):
        checklist_items = validated_data.pop("checklist_items", [])
        if not validated_data.pop("notes_prefilled", False):
            # Read before the new row exists, under the establishment lock.
            carry_requirement_notes(current_inspection(validated_data["establishment"]), checklist_items)
        if not validated_data.get("is_draft", False):
            validated_data["finalized_at"] = timezone.now()
        if self._store_base:
            validated_data["base_inspection_id"] = self._base_id
            validated_data["base_inspection_known_empty"] = self._known_empty
        if validated_data.get("is_draft", False):
            validated_data["expected_requirement_catalogue"] = self._catalogue_snapshot
        inspection = SanitaryInspection.objects.create(**validated_data)
        ensure_finalized_is_current(inspection)

        for item in checklist_items:
            SanitaryInspectionChecklistItem.objects.create(
                inspection=inspection,
                **item,
            )

        self._store_computed_status(inspection)
        return inspection

    def update(self, instance, validated_data):
        checklist_items = validated_data.pop("checklist_items", None)
        validated_data.pop("notes_prefilled", None)  # An update never carries notes.
        if instance.is_draft and not validated_data.get("is_draft", True):
            validated_data["finalized_at"] = timezone.now()

        for field, value in validated_data.items():
            setattr(instance, field, value)
        if self._store_base:
            instance.base_inspection_id = self._base_id

        instance.save()
        ensure_finalized_is_current(instance)

        if checklist_items is not None:
            if self._retaining_draft:
                saved = {row.pk: row for row in instance.checklist_items.all()}
                for item in checklist_items:
                    row_id = item.pop("id", None)
                    if row_id is None:
                        instance.checklist_items.create(**item)
                    else:
                        row = saved[row_id]
                        fields = [field for field in ("is_complied", "notes") if field in item]
                        for field in fields:
                            setattr(row, field, item[field])
                        if fields:
                            row.save(update_fields=fields)
            else:
                instance.checklist_items.all().delete()
                for item in checklist_items:
                    SanitaryInspectionChecklistItem.objects.create(inspection=instance, **item)

        if self._retaining_draft:  # A draft or its finalization; never an already final record.
            self._store_computed_status(instance)
        return instance


# ============================================================
# HOUSEHOLD SANITATION SERIALIZER
# ============================================================


class HouseholdRemarksChanged(APIException):
    """A remarks edit was made on stale data: someone else changed the remarks first."""

    status_code = 409
    default_code = "remarks_changed"


class HouseholdSanitationRecordSerializer(SanitationLocationSerializer):
    # No serializer defaults: omitted fields must survive full and partial updates.
    # Optional precondition for a remarks edit: the remarks the client last saw. When it no
    # longer matches the stored text the update is refused (409 remarks_changed) and nothing
    # is written. Older clients never send it and keep the previous behaviour.
    expected_remarks = serializers.CharField(
        write_only=True, required=False, allow_blank=True, allow_null=False, trim_whitespace=False,
    )
    house_number = serializers.CharField(
        max_length=120, required=False, allow_blank=True, allow_null=False,
    )
    sitio = serializers.CharField(
        max_length=120, required=False, allow_blank=True, allow_null=False,
    )
    toilet_type_label = serializers.CharField(
        source="get_toilet_type_display",
        read_only=True,
    )
    water_level_label = serializers.CharField(
        source="get_water_level_display",
        read_only=True,
    )
    waste_disposal_label = serializers.CharField(
        source="get_waste_disposal_display",
        read_only=True,
    )
    status_label = serializers.CharField(
        source="get_status_display",
        read_only=True,
    )
    total_members = serializers.IntegerField(read_only=True)
    coordinates = serializers.SerializerMethodField()
    risk_score = serializers.SerializerMethodField()
    risk_level = serializers.SerializerMethodField()

    class Meta:
        model = HouseholdSanitationRecord
        # The status is computed from the answers on every save; a status sent by a client is ignored.
        extra_kwargs = {"remarks": {"trim_whitespace": False}, "status": {"read_only": True}}
        fields = [
            "id",
            "household_code",
            "household_head",
            "barangay",
            "address",
            "house_number",
            "sitio",
            "male_count",
            "female_count",
            "total_members",
            "toilet_type",
            "toilet_type_label",
            "septic_tank_type",
            "water_level",
            "water_level_label",
            "water_source",
            "waste_disposal",
            "waste_disposal_label",
            "status",
            "status_label",
            "latitude",
            "longitude",
            "coordinates",
            "location_source",
            "location_accuracy_m",
            "location_captured_at",
            "location_reported_mock",
            "location_capture",
            "sitio_reference",
            "sitio_source",
            "risk_score",
            "risk_level",
            "remarks",
            "expected_remarks",
            "last_survey_date",
            "created_at",
            "updated_at",
        ]

    def validate_expected_remarks(self, value):
        if not isinstance(self.initial_data.get("expected_remarks"), str):
            raise serializers.ValidationError("Send the remarks as text.")
        return value

    def create(self, validated_data):
        # A new household has no earlier remarks to protect.
        validated_data.pop("expected_remarks", None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if "expected_remarks" not in validated_data:
            return super().update(instance, validated_data)
        expected = validated_data.pop("expected_remarks")
        using = instance._state.db or router.db_for_write(type(instance), instance=instance)
        with transaction.atomic(using=using):
            current = type(instance).objects.using(using).select_for_update().get(pk=instance.pk)
            if current.remarks != expected:
                raise HouseholdRemarksChanged({
                    "code": "remarks_changed",
                    "detail": "The remarks were changed by someone else after you opened this household. "
                              "Review the latest remarks before saving again.",
                    "remarks": current.remarks,
                })
            return super().update(current, validated_data)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        toilet_type = attrs.get("toilet_type", getattr(self.instance, "toilet_type", None))
        if attrs.get("septic_tank_type") == "septic_tank":
            raise serializers.ValidationError({
                "septic_tank_type": "Septic tank is a legacy value. Select Bottomless or Vault-sealed.",
            })
        if (
            self.instance is not None
            and self.instance.septic_tank_type == "septic_tank"
            and self.instance.toilet_type in ("water_sealed", "pour_flush")
            and toilet_type in ("water_sealed", "pour_flush")
            and toilet_type != self.instance.toilet_type
            and attrs.get("septic_tank_type") not in ("bottomless", "vault_sealed")
        ):
            raise serializers.ValidationError({
                "septic_tank_type": "Select Bottomless or Vault-sealed when changing this legacy toilet configuration.",
            })
        if toilet_type in ("pit_latrine", "none"):
            # Clear submitted or legacy values, including on unrelated updates.
            attrs["septic_tank_type"] = None
        return attrs

    def get_coordinates(self, obj):
        return {
            "lat": obj.latitude,
            "lng": obj.longitude,
        }

    def get_risk_score(self, obj):
        score = 0

        if obj.status == "violation":
            score += 35
        elif obj.status == "for_completion":
            score += 20

        if obj.toilet_type == "none":
            score += 30
        elif obj.toilet_type == "pit_latrine":
            score += 15

        if obj.water_level == "level_1":
            score += 20

        if obj.waste_disposal in ["burned", "dumped"]:
            score += 20

        return min(score, 100)

    def get_risk_level(self, obj):
        score = self.get_risk_score(obj)

        if score >= 70:
            return "High Risk"
        if score >= 35:
            return "Medium Risk"
        return "Low Risk"


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "title",
            "message",
            "notification_type",
            "severity",
            "module",
            "is_read",
            "read_at",
            "action_url",
            "created_at",
            # Additive (N2): what the notice is about, so a client never has to read the title.
            "related_model",
            "related_object_id",
        ]
        read_only_fields = fields


class NotificationPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "title",
            "message",
            "notification_type",
            "severity",
            "module",
            "action_url",
            "is_active",
            "created_at",
            "expires_at",
        ]
        read_only_fields = ["id", "notification_type", "created_at"]


import re

from .models import TOURISM_THEME_DEFAULT_COLOR, EmergencyContact, TourismThemeSetting

TOURISM_THEME_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
TOURISM_THEME_MAX_SAVED_COLORS = 12
TOURISM_THEME_MAX_LABEL_LENGTH = 40
TOURISM_THEME_ORIGINAL_LABEL = "Original (Green)"


class TourismThemeReadSerializer(serializers.ModelSerializer):
    """Public read shape. Never includes updated_by or any username."""

    class Meta:
        model = TourismThemeSetting
        fields = [
            "primary_color",
            "mobile_follows_web",
            "mobile_primary_color",
            "saved_colors",
            "updated_at",
        ]
        read_only_fields = fields


class TourismThemeWriteSerializer(serializers.Serializer):
    primary_color = serializers.CharField(max_length=7)
    mobile_follows_web = serializers.BooleanField(required=False)
    mobile_primary_color = serializers.CharField(max_length=7, required=False, allow_blank=True)
    saved_colors = serializers.JSONField(required=False)

    def validate_primary_color(self, value):
        if not TOURISM_THEME_HEX_RE.match(value):
            raise serializers.ValidationError("Enter a colour as #RRGGBB.")
        return value.upper()

    def validate_mobile_primary_color(self, value):
        if value and not TOURISM_THEME_HEX_RE.match(value):
            raise serializers.ValidationError("Enter a colour as #RRGGBB, or leave it empty.")
        return value.upper()

    def validate_saved_colors(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Saved colours must be a list.")
        if len(value) > TOURISM_THEME_MAX_SAVED_COLORS:
            raise serializers.ValidationError(
                f"Saved colours can hold at most {TOURISM_THEME_MAX_SAVED_COLORS} entries."
            )

        cleaned = []
        for index, item in enumerate(value):
            if not isinstance(item, dict) or set(item.keys()) != {"hex", "label"}:
                raise serializers.ValidationError(
                    f"Entry {index + 1} must be an object with exactly \"hex\" and \"label\"."
                )
            hex_value, label = item["hex"], item["label"]
            if not isinstance(hex_value, str) or not TOURISM_THEME_HEX_RE.match(hex_value):
                raise serializers.ValidationError(f"Entry {index + 1}: hex must be #RRGGBB.")
            if not isinstance(label, str) or not label.strip():
                raise serializers.ValidationError(f"Entry {index + 1}: label must be a non-empty string.")
            if len(label.strip()) > TOURISM_THEME_MAX_LABEL_LENGTH:
                raise serializers.ValidationError(
                    f"Entry {index + 1}: label can be at most {TOURISM_THEME_MAX_LABEL_LENGTH} characters."
                )
            cleaned.append({"hex": hex_value.upper(), "label": label.strip()})

        # The original green is always available to return to: the server
        # restores it rather than trusting the UI to keep it.
        if not any(item["hex"] == TOURISM_THEME_DEFAULT_COLOR for item in cleaned):
            cleaned.insert(0, {"hex": TOURISM_THEME_DEFAULT_COLOR, "label": TOURISM_THEME_ORIGINAL_LABEL})
            if len(cleaned) > TOURISM_THEME_MAX_SAVED_COLORS:
                raise serializers.ValidationError(
                    f"Saved colours can hold at most {TOURISM_THEME_MAX_SAVED_COLORS} entries, "
                    "including the Original (Green)."
                )
        return cleaned


class PublicEmergencyContactSerializer(serializers.ModelSerializer):
    """An emergency contact as the PUBLIC (the mobile app) reads it.

    An explicit list, read-only: the order is already applied and only active
    contacts are sent, so display_order and is_active are not part of it.
    """

    class Meta:
        model = EmergencyContact
        fields = ["id", "name", "contact_numbers", "email", "description", "icon"]
        read_only_fields = fields
