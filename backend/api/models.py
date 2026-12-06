import math
import random
from uuid import uuid4
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models, router, transaction
from django.db.models.functions import Cast, Concat, Lower, Trim


class LoginAdmissionBucket(models.Model):
    """Bounded login reservations; deliberately independent of cache eviction."""

    key = models.CharField(max_length=66, primary_key=True)
    entries = models.JSONField(default=list)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "api_login_admission_bucket"
        indexes = [models.Index(fields=["expires_at"], name="login_admit_exp_idx")]


MAUBAN_BARANGAY_CENTERS = {
    "Abo-abo": (14.225, 121.670),
    "Alitap": (14.140, 121.715),
    "Baao": (14.160, 121.680),
    "Bagong Bayan": (14.185, 121.731),
    "Balaybalay": (14.110, 121.660),
    "Bato": (14.200, 121.680),
    "Cagbalete I": (14.230, 121.820),
    "Cagbalete II": (14.220, 121.830),
    "Cagsiay I": (14.260, 121.710),
    "Cagsiay II": (14.250, 121.715),
    "Cagsiay III": (14.240, 121.720),
    "Concepcion": (14.190, 121.690),
    "Daungan": (14.187, 121.735),
    "Liwayway": (14.140, 121.690),
    "Lual": (14.190, 121.728),
    "Lual Rural": (14.195, 121.725),
    "Lucutan": (14.175, 121.670),
    "Luya-luya": (14.130, 121.680),
    "Mabato": (14.080, 121.630),
    "Macasin": (14.180, 121.680),
    "Polo": (14.175, 121.730),
    "Remedios I": (14.230, 121.660),
    "Remedios II": (14.235, 121.650),
    "Rizaliana": (14.184, 121.730),
    "Rosario": (14.183, 121.729),
    "Sadsaran": (14.186, 121.732),
    "San Gabriel": (14.100, 121.650),
    "San Isidro": (14.160, 121.725),
    "San Jose": (14.130, 121.710),
    "San Lorenzo": (14.210, 121.720),
    "San Miguel": (14.170, 121.690),
    "San Rafael": (14.090, 121.640),
    "San Roque": (14.240, 121.690),
    "San Vicente": (14.188, 121.733),
    "Santa Lucia": (14.182, 121.734),
    "Santol": (14.120, 121.670),
    "Santo Angel": (14.181, 121.735),
    "Santo Niño": (14.095, 121.800),
    "Soledad": (14.070, 121.620),
    "Tapucan": (14.150, 121.720),
}


def resolve_barangay_coordinates(barangay_name):
    base = MAUBAN_BARANGAY_CENTERS.get(barangay_name, (14.185, 121.731))
    offset_lat = random.uniform(-0.004, 0.004)
    offset_lng = random.uniform(-0.004, 0.004)
    return round(base[0] + offset_lat, 6), round(base[1] + offset_lng, 6)


ROLE_ADMIN = "admin"
ROLE_TOURISM = "tourism"
ROLE_SANITATION = "sanitation"
ROLE_ESTABLISHMENT = "establishment"
ROLE_TOURIST = "tourist"
ROLE_RESORT = "resort"

USER_ROLE_CHOICES = [
    (ROLE_ADMIN, "System Admin"),
    (ROLE_TOURISM, "Tourism Office"),
    (ROLE_SANITATION, "Sanitary Section"),
    (ROLE_ESTABLISHMENT, "Establishment Owner"),
    (ROLE_TOURIST, "Tourist"),
    (ROLE_RESORT, "Resort Staff"),
]

# What a "sanitation" account is for. Office staff and field accounts share the
# role, so this marker decides who may manage whom on the Staff / Inspector
# Accounts page. Blank means unclassified (behaves as before the marker).
SANITATION_ACCOUNT_UNCLASSIFIED = ""
SANITATION_ACCOUNT_OFFICE = "office"
SANITATION_ACCOUNT_BARANGAY_SANIDAD = "barangay_sanidad"
SANITATION_ACCOUNT_ESTABLISHMENT_INSPECTOR = "establishment_inspector"
SANITATION_ACCOUNT_HOUSEHOLD_SURVEYOR = "household_surveyor"
SANITATION_FIELD_ACCOUNT_TYPES = (
    SANITATION_ACCOUNT_BARANGAY_SANIDAD,
    SANITATION_ACCOUNT_ESTABLISHMENT_INSPECTOR,
    SANITATION_ACCOUNT_HOUSEHOLD_SURVEYOR,
)
SANITATION_ACCOUNT_TYPE_CHOICES = [
    (SANITATION_ACCOUNT_UNCLASSIFIED, "Unclassified"),
    (SANITATION_ACCOUNT_OFFICE, "Sanitation Office"),
    (SANITATION_ACCOUNT_BARANGAY_SANIDAD, "Barangay Sanidad"),
    (SANITATION_ACCOUNT_ESTABLISHMENT_INSPECTOR, "Establishment Inspector"),
    (SANITATION_ACCOUNT_HOUSEHOLD_SURVEYOR, "Household Surveyor"),
]

MODULE_TOURISM = "tourism"
MODULE_SANITATION = "sanitation"

MODULE_CHOICES = [
    (MODULE_TOURISM, "Tourism"),
    (MODULE_SANITATION, "Sanitation"),
]

ACTION_CREATE = "create"
ACTION_UPDATE = "update"
ACTION_DELETE = "delete"

ACTIVITY_ACTION_CHOICES = [
    (ACTION_CREATE, "Create"),
    (ACTION_UPDATE, "Update"),
    (ACTION_DELETE, "Delete"),
]


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    # A profile made without a role is a tourist, the one role that reaches no module: it used to be the Tourism Office, which made an account
    # that nobody gave a role into staff. Changing the default does not touch a row that already exists.
    role = models.CharField(
        max_length=20,
        choices=USER_ROLE_CHOICES,
        default=ROLE_TOURIST,
    )
    # The resort a resort staff account works for. Many accounts can point to the same resort (one per person); the resort is not required (every other
    # role has none). Not the same as Resort.user, which is the one owner account of a resort.
    resort = models.ForeignKey(
        "Resort",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="staff_profiles",
    )
    # Only meaningful for role "sanitation"; blank (unclassified) for everyone else.
    sanitation_account_type = models.CharField(
        max_length=32,
        blank=True,
        default=SANITATION_ACCOUNT_UNCLASSIFIED,
        # A real database default, so a backend that does not know the column yet
        # (the one still serving during a deploy) can keep inserting profiles.
        db_default=SANITATION_ACCOUNT_UNCLASSIFIED,
        choices=SANITATION_ACCOUNT_TYPE_CHOICES,
    )

    class Meta:
        ordering = ["user__username"]

    def __str__(self):
        return f"{self.user.username} - {self.get_role_display()}"


class ActivityLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="activity_logs",
    )
    module = models.CharField(max_length=20, choices=MODULE_CHOICES)
    action = models.CharField(max_length=20, choices=ACTIVITY_ACTION_CHOICES)
    record_type = models.CharField(max_length=80)
    record_id = models.CharField(max_length=80, blank=True)
    record_label = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["record_id"],
                condition=models.Q(module="sanitation", record_type="SanitationPublicSubmission"),
                name="uniq_sanitation_public_digest",
            ),
        ]

    def __str__(self):
        actor = self.user.username if self.user_id else "Deleted user"
        return f"{actor} {self.action} {self.record_label}"


class Barangay(models.Model):
    name = models.CharField(max_length=120, unique=True)
    municipality = models.CharField(max_length=120, default="Mauban")
    province = models.CharField(max_length=120, default="Quezon")
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "Barangays"

    def __str__(self):
        return self.name


class Sitio(models.Model):
    """Configured reference choices. Historical record text is preserved separately."""
    barangay = models.ForeignKey(Barangay, on_delete=models.PROTECT, related_name="sitios")
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(Lower(Trim("name")), "barangay", name="sitio_barangay_name_unique"),
        ]

    def save(self, *args, **kwargs):
        self.name = self.name.strip()
        if not self.name:
            raise ValidationError({"name": "A Sitio name is required."})
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


LOCATION_SOURCE_CHOICES = [("unknown", "Unknown"), ("manual", "Manual"),
                           ("device_reported", "Device-reported")]
SITIO_SOURCE_CHOICES = [("unknown", "Unknown"), ("manual", "Manual"),
                        ("configured", "Configured reference")]


# Tourism models
TOURIST_RECORD_COUNT_FIELDS = [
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
]

TOURIST_RECORD_REQUIRED_FIELDS = [
    "full_name",
    "contact_number",
    "arrival_date",
    "country",
    "region",
    "province",
    "itinerary",
    "resort",
    "travel_mode",
    "boat_type",
    "visit_purpose",
]

BOOKING_STATUS_PENDING = "pending"
BOOKING_STATUS_ARRIVED = "arrived"
# The stored value is "no_show", but people are shown "Cancelled" since 2026-11-12,
# at the request of the person who checks the system. The value was not renamed so
# that the data already in the database is not touched.
BOOKING_STATUS_NO_SHOW = "no_show"

BOOKING_STATUS_CHOICES = [
    (BOOKING_STATUS_PENDING, "Pending"),
    (BOOKING_STATUS_ARRIVED, "Arrived"),
    (BOOKING_STATUS_NO_SHOW, "Cancelled"),
]


COUNTRY_TYPE_LOCAL = "local"
COUNTRY_TYPE_FOREIGN = "foreign"

# Required only when the country is the Philippines (type "local").
TOURIST_RECORD_LOCATION_FIELDS = ("region", "province")


def country_requires_location(country):
    """Whether a record from this country must name a region and province.

    `country` is a Country or its id. Only a country typed "foreign" may leave
    them empty; a missing or unknown country keeps them required, so the
    record fails the old way rather than slipping through.
    """
    if country in (None, "", 0):
        return True

    country_type = getattr(country, "type", None)
    if country_type is None:
        try:
            country_type = (
                Country.objects.filter(pk=country).values_list("type", flat=True).first()
            )
        except (TypeError, ValueError, ValidationError):
            return True

    return country_type != COUNTRY_TYPE_FOREIGN


def validate_tourist_record_values(values):
    errors = {}

    def add_error(field, message):
        errors.setdefault(field, []).append(message)

    requires_location = country_requires_location(values.get("country"))

    for field in TOURIST_RECORD_REQUIRED_FIELDS:
        if field in TOURIST_RECORD_LOCATION_FIELDS and not requires_location:
            continue

        value = values.get(field)
        if value in (None, "", 0) or (
            isinstance(value, str) and not value.strip()
        ):
            add_error(field, "This field is required.")

    counts = {}
    for field in TOURIST_RECORD_COUNT_FIELDS:
        value = values.get(field, 0)
        if value in (None, ""):
            value = 0

        try:
            value = int(value)
        except (TypeError, ValueError):
            add_error(field, "Must be a whole number.")
            value = 0

        if value < 0:
            add_error(field, "Cannot be negative.")

        counts[field] = value

    total_visitors = counts["total_visitors"]
    visitor_classification_total = (
        counts["foreigner_count"]
        + counts["filipino_count"]
    )
    gender_total = counts["total_male"] + counts["total_female"]
    age_total = counts["age_0_7"] + counts["age_8_59"] + counts["age_60_above"]

    if total_visitors != visitor_classification_total:
        add_error(
            "total_visitors",
            "Must equal foreigner_count + filipino_count.",
        )

    if counts["maubanin_count"] > counts["filipino_count"]:
        add_error(
            "maubanin_count",
            "Maubanin count cannot be greater than the Filipino count.",
        )

    if total_visitors != gender_total:
        add_error("total_visitors", "Must equal total_male + total_female.")

    if total_visitors != age_total:
        add_error(
            "total_visitors",
            "Must equal age_0_7 + age_8_59 + age_60_above.",
        )

    if counts["special_group_count"] > total_visitors:
        add_error(
            "special_group_count",
            "Cannot be greater than total_visitors.",
        )

    if counts["discounted_count"] > total_visitors:
        add_error(
            "discounted_count",
            "Discounted count cannot be greater than the total number of visitors.",
        )

    return errors


class NamedReference(models.Model):
    id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=120)

    class Meta:
        abstract = True
        ordering = ["id"]

    def __str__(self):
        return self.name


class ActiveOption(models.Model):
    """For the choices an admin can retire (item: registration options).

    An inactive option is not offered for NEW registrations, but it stays on
    the records that already point at it and in the reports: never delete a
    choice that has history. db_default so that a row inserted by code that
    does not know this column (the old instance during a deploy) gets True.
    """

    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        abstract = True


class Country(NamedReference):
    type = models.CharField(max_length=20, default="local")

    class Meta(NamedReference.Meta):
        verbose_name_plural = "countries"


class Region(NamedReference):
    code = models.CharField(max_length=10, blank=True)


class Province(NamedReference):
    region = models.ForeignKey(
        Region,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="provinces",
    )
    code = models.CharField(max_length=10, blank=True)


class Itinerary(NamedReference, ActiveOption):
    # How long the stay is.
    #   None = not set yet: the reports count it as 0 nights. The NAME is never read.
    #   0    = same day.
    #   N    = N nights.
    # Overnight = nights * people, Same Day = (nights + 1) * people
    # (services/tourism.py stay_counts).
    stay_nights = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta(NamedReference.Meta):
        verbose_name_plural = "itineraries"


class TravelMode(NamedReference, ActiveOption):
    pass


class BoatType(NamedReference, ActiveOption):
    # Whether a booking on this boat takes a Boat Capacity and Fare. The web
    # form reads this instead of the boat's name.
    requires_capacity_fare = models.BooleanField(default=False)


class VisitPurpose(NamedReference, ActiveOption):
    pass


class Resort(models.Model):
    resort_id = models.PositiveIntegerField(primary_key=True)
    resort_name = models.CharField(max_length=160)
    with_mayors_permit = models.BooleanField(default=False)
    type = models.CharField(max_length=80)
    location = models.CharField(max_length=220)
    short_description = models.TextField()
    tourism_rating = models.FloatField(default=0)
    access = models.CharField(max_length=80)
    itinerary_ids = models.JSONField(default=list)
    image_key = models.CharField(max_length=80, blank=True)
    monthly_arrivals = models.PositiveIntegerField(default=0)
    # The lowest price a visitor pays here, in pesos ("Starting price" on the web form and the phone). Optional: null means nobody has said, and the
    # screens then show nothing (never 0). Staff-written. No default and no backfill.
    starting_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    # The highest price, for a range ("₱1,500-₱2,000"). Optional like the starting price; the serializer requires a starting price when this is set
    # and refuses a value below it (equal is fine). No default and no backfill.
    price_up_to = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    # Whether the app offers this destination (its list and the registration form). An inactive one stays on the web and in every
    # record that names it; it is never deleted by being inactive.
    is_active = models.BooleanField(default=True)
    # Made up by an import for a booking that named a resort nobody has set up (see services/placeholder_resorts.py). Its coordinates are the
    # middle of the town, which is not a place, so the GIS map leaves it off. Set by the importers; cleared by the server when an admin saves the
    # resort with a coordinate that is not the import's. Not a thing an admin switches by hand.
    is_placeholder = models.BooleanField(default=False, db_default=False)
    # The ONE resort the online booking import puts a booking in when the resort it names is not one we know ("Others / Private Residence"). It is found
    # by this flag and never by an id: ids are not the same in every database (it was 16 in the live one and some other resort in the local one). Unlike
    # is_placeholder, it is not cleared when an admin saves the resort, or gives it a coordinate, or renames it: the flag says what the resort is FOR.
    # Not a field of any serializer: nothing a client sends can set or clear it.
    is_fallback = models.BooleanField(default=False, db_default=False)
    latitude = models.FloatField()
    longitude = models.FloatField()
    images = models.JSONField(default=list, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resorts",
    )

    class Meta:
        ordering = ["resort_id"]

    def __str__(self):
        return self.resort_name


class FeedbackEntry(models.Model):
    STATUS_POSITIVE = "positive"
    STATUS_NEUTRAL = "neutral"
    STATUS_NEGATIVE = "negative"

    STATUS_CHOICES = [
        (STATUS_POSITIVE, "Positive"),
        (STATUS_NEUTRAL, "Neutral"),
        (STATUS_NEGATIVE, "Negative"),
    ]

    destination = models.ForeignKey(
        Resort,
        on_delete=models.CASCADE,
        related_name="feedback_entries",
    )
    reviewer = models.CharField(max_length=120)
    rating = models.PositiveSmallIntegerField(default=5)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_POSITIVE,
    )
    date = models.DateField()
    title = models.CharField(max_length=160)
    message = models.TextField()
    reply = models.TextField(blank=True)
    # The survey ID of the visit that made this review possible. mobile_feedback_submit sets it, and only AFTER the visit has been checked (the survey
    # ID names a record, the contact number is that record's, it is at this destination, and it was scanned on arrival). It is how a tourist, who has
    # no account, asks "has the office answered MY reviews": the survey ID and the contact number of the pass (mobile_feedback_replies). It is in NO
    # serializer: nobody is shown it. A review made before this column existed has none, and is never guessed to belong to anybody.
    survey_id = models.CharField(max_length=30, null=True, blank=True, db_index=True)
    photos = models.JSONField(default=list, blank=True)
    # Moderation: a hidden review is not shown to the public and does not count
    # in the destination's rating. Set only by the hide / unhide actions, from
    # the logged-in user (never from what a client sends).
    is_hidden = models.BooleanField(default=False)
    hidden_at = models.DateTimeField(null=True, blank=True)
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hidden_feedback_entries",
    )

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.reviewer} - {self.destination}"

    @staticmethod
    def _recalculate_rating(destination):
        from django.db.models import Avg
        # A hidden review does not count. With all of them hidden (or none) the
        # average is None and the rating is 0.0, as for a destination without
        # reviews.
        avg_rating = (
            destination.feedback_entries.filter(is_hidden=False)
            .aggregate(Avg("rating"))["rating__avg"]
        )
        if avg_rating is not None:
            destination.tourism_rating = round(float(avg_rating), 1)
        else:
            destination.tourism_rating = 0.0
        destination.save(update_fields=["tourism_rating"])


from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver


@receiver(post_save, sender=FeedbackEntry)
def update_resort_rating_on_save(sender, instance, **kwargs):
    FeedbackEntry._recalculate_rating(instance.destination)


@receiver(post_delete, sender=FeedbackEntry)
def update_resort_rating_on_delete(sender, instance, **kwargs):
    FeedbackEntry._recalculate_rating(instance.destination)


@receiver(post_save, sender="api.TouristRecord")
def request_no_show_sweep_on_save(sender, instance, **kwargs):
    # The once-a-day no-show sweep must also catch a booking saved today with a
    # past arrival date, so any tourist record write makes the next GET sweep.
    from .services.no_show import mark_no_show_sweep_needed

    mark_no_show_sweep_needed()


class TouristStat(models.Model):
    total_arrivals = models.IntegerField()
    monthly_visits = models.IntegerField()
    top_destinations = models.IntegerField()
    satisfaction = models.FloatField()


class TouristRecord(models.Model):
    survey_id = models.CharField(max_length=30, primary_key=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    email = models.EmailField(blank=True)
    consent_confirmed = models.BooleanField(default=True)
    first_name = models.CharField(max_length=60, blank=True, default="")
    last_name = models.CharField(max_length=60, blank=True, default="")
    full_name = models.CharField(max_length=120, blank=True, default="")
    contact_number = models.CharField(max_length=120, blank=True)
    country = models.ForeignKey(
        Country,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    # Only a Philippine (local) country needs a region and province; a
    # foreign record may leave both empty. See validate_tourist_record_values.
    region = models.ForeignKey(
        Region,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    province = models.ForeignKey(
        Province,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    country_of_origin = models.CharField(max_length=120, blank=True)
    foreigner_count = models.PositiveIntegerField(default=0)
    filipino_count = models.PositiveIntegerField(default=0)
    maubanin_count = models.PositiveIntegerField(default=0)
    total_visitors = models.PositiveIntegerField(default=0)
    total_male = models.PositiveIntegerField(default=0)
    total_female = models.PositiveIntegerField(default=0)
    special_group_count = models.PositiveIntegerField(default=0)
    # How many people in this booking pay the discounted entrance fee. One
    # person counts once; it is not part of the nationality, gender or age
    # balances, and special_group_count has nothing to do with money.
    # db_default keeps a database default, so code that does not know this
    # column (the old instance during a deploy) can still insert records.
    discounted_count = models.PositiveIntegerField(default=0, db_default=0)
    age_0_7 = models.PositiveIntegerField(default=0)
    age_8_59 = models.PositiveIntegerField(default=0)
    age_60_above = models.PositiveIntegerField(default=0)
    arrival_date = models.DateField()
    itinerary = models.ForeignKey(
        Itinerary,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    resort = models.ForeignKey(
        Resort,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    travel_mode = models.ForeignKey(
        TravelMode,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    boat_type = models.ForeignKey(
        BoatType,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    boat_capacity_fare = models.CharField(max_length=160, blank=True)
    parking_space = models.CharField(max_length=220, blank=True)
    visit_purpose = models.ForeignKey(
        VisitPurpose,
        on_delete=models.PROTECT,
        related_name="tourist_records",
    )
    status = models.CharField(
        max_length=20,
        choices=BOOKING_STATUS_CHOICES,
        default=BOOKING_STATUS_PENDING,
    )
    # Who received the visitor, and when: set by the check-in of the staff QR scanner (and by the last one, when it is done again). Null for a
    # record nobody has checked in. A column, so that the count of who received how many does not depend on the wording of an ActivityLog label.
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="checked_in_records",
    )
    checked_in_at = models.DateTimeField(null=True, blank=True)
    # Archive: a record taken off the Record Management TABLE, and nowhere else. It is never deleted (the data is the tourist's), and an archived
    # record is still counted by every figure (cards, dashboard, Analytics, exports, mobile). Who and when are set only by the archive and
    # unarchive actions, from the logged-in user and the server's clock, never from what a client sends (as for FeedbackEntry.is_hidden).
    is_archived = models.BooleanField(default=False, db_default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="archived_tourist_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-arrival_date", "survey_id"]
        indexes = [
            models.Index(
                fields=["status", "arrival_date"],
                name="tourist_status_arrival_idx",
            ),
            models.Index(fields=["arrival_date"], name="tourist_arrival_idx"),
            models.Index(
                fields=["resort", "arrival_date"],
                name="tourist_resort_arrival_idx",
            ),
            models.Index(fields=["region"], name="tourist_region_idx"),
            models.Index(fields=["province"], name="tourist_province_idx"),
        ]

    def __str__(self):
        return f"{self.survey_id} - {self.full_name}"

    def clean(self):
        values = {
            "full_name": self.full_name,
            "contact_number": self.contact_number,
            "arrival_date": self.arrival_date,
            "country": self.country_id,
            "region": self.region_id,
            "province": self.province_id,
            "itinerary": self.itinerary_id,
            "resort": self.resort_id,
            "travel_mode": self.travel_mode_id,
            "boat_type": self.boat_type_id,
            "visit_purpose": self.visit_purpose_id,
        }

        for field in TOURIST_RECORD_COUNT_FIELDS:
            values[field] = getattr(self, field)

        errors = validate_tourist_record_values(values)
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.first_name or self.last_name:
            self.full_name = f"{self.first_name} {self.last_name}".strip()
        elif self.full_name and not self.first_name and not self.last_name:
            parts = self.full_name.strip().split(" ")
            self.last_name = parts[-1] if len(parts) > 1 else ""
            self.first_name = " ".join(parts[:-1]) if len(parts) > 1 else parts[0]
        super().save(*args, **kwargs)


class ResortMonthlyArrival(models.Model):
    resort = models.ForeignKey(
        Resort,
        on_delete=models.CASCADE,
        related_name="historical_monthly_arrivals",
    )
    year = models.PositiveIntegerField(default=2025)
    month = models.PositiveIntegerField()
    total_arrivals = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("resort", "year", "month")
        ordering = ["year", "month", "resort__resort_name"]

    def __str__(self):
        return (
            f"{self.resort.resort_name} - "
            f"{self.month}/{self.year}: {self.total_arrivals}"
        )


# ============================================================
# SANITATION MODULE MODELS
# Business / Permit Side
# ============================================================

SANITARY_PERMIT_SIZE_SP = "sp"
SANITARY_PERMIT_SIZE_LARGE = "large"

SANITARY_PERMIT_SIZE_CHOICES = [
    (SANITARY_PERMIT_SIZE_SP, "SP"),
    (SANITARY_PERMIT_SIZE_LARGE, "Large"),
]

SANITARY_FREQUENCY_MONTHLY = "monthly"
SANITARY_FREQUENCY_QUARTERLY = "quarterly"
SANITARY_FREQUENCY_ANNUAL = "annual"

SANITARY_FREQUENCY_CHOICES = [
    (SANITARY_FREQUENCY_MONTHLY, "Monthly"),
    (SANITARY_FREQUENCY_QUARTERLY, "Quarterly"),
    (SANITARY_FREQUENCY_ANNUAL, "Annual"),
]

SANITARY_STATUS_GOOD = "good_standing"
SANITARY_STATUS_UPCOMING = "upcoming"
SANITARY_STATUS_FOR_COMPLETION = "for_completion"
SANITARY_STATUS_VIOLATION = "violation"
SANITARY_STATUS_NO_PERMIT = "no_permit"

# An establishment nobody has inspected yet has no compliance finding at all.
# This is the default so a new record cannot claim Good Standing it has not
# earned. It is deliberately excluded from compliance-rate arithmetic.
SANITARY_STATUS_NOT_YET_INSPECTED = "not_yet_inspected"

SANITARY_STATUS_CHOICES = [
    (SANITARY_STATUS_NOT_YET_INSPECTED, "Not Yet Inspected"),
    (SANITARY_STATUS_GOOD, "Good Standing"),
    (SANITARY_STATUS_UPCOMING, "Upcoming"),
    (SANITARY_STATUS_FOR_COMPLETION, "For Completion"),
    (SANITARY_STATUS_VIOLATION, "Violation"),
    (SANITARY_STATUS_NO_PERMIT, "No Permit"),
]

# An inspection's own result can never be "not yet inspected": by the time one
# is recorded, the visit has happened. Kept separate so the establishment's
# status can carry that state without offering it as an inspection outcome.
SANITARY_INSPECTION_RESULT_CHOICES = [
    (value, label)
    for value, label in SANITARY_STATUS_CHOICES
    if value != SANITARY_STATUS_NOT_YET_INSPECTED
]

PERMIT_STATUS_ACTIVE = "active"
PERMIT_STATUS_RENEWAL_DUE = "renewal_due"
PERMIT_STATUS_CONDITIONAL = "conditional"
PERMIT_STATUS_SUSPENDED = "suspended"
PERMIT_STATUS_NO_PERMIT = "no_permit"

PERMIT_STATUS_CHOICES = [
    (PERMIT_STATUS_ACTIVE, "Active"),
    (PERMIT_STATUS_RENEWAL_DUE, "Active - Renewal Due"),
    (PERMIT_STATUS_CONDITIONAL, "Conditional"),
    (PERMIT_STATUS_SUSPENDED, "Suspended"),
    (PERMIT_STATUS_NO_PERMIT, "No Permit"),
]

ENFORCEMENT_STAGE_CHOICES = [
    ("", "Not recorded"),
    ("warning", "Warning"),
    ("nov_1", "Notice of Violation 1"),
    ("nov_2", "Notice of Violation 2"),
    ("nov_3", "Notice of Violation 3"),
    ("suspension", "Suspension"),
]

RENEWAL_STAGE_NOTICE_SENT = "notice_sent"
RENEWAL_STAGE_APPLICATION_FILED = "application_filed"
RENEWAL_STAGE_REQUIREMENTS_REVIEW = "requirements_review"
RENEWAL_STAGE_INSPECTION_SCHEDULED = "inspection_scheduled"
RENEWAL_STAGE_PAYMENT_PENDING = "payment_pending"
RENEWAL_STAGE_APPROVED = "approved"
RENEWAL_STAGE_RELEASED = "released"
RENEWAL_STAGE_LAPSED = "lapsed"

RENEWAL_STAGE_CHOICES = [
    (RENEWAL_STAGE_NOTICE_SENT, "Notice Sent"),
    (RENEWAL_STAGE_APPLICATION_FILED, "Application Filed"),
    (RENEWAL_STAGE_REQUIREMENTS_REVIEW, "Requirements Review"),
    (RENEWAL_STAGE_INSPECTION_SCHEDULED, "Inspection Scheduled"),
    (RENEWAL_STAGE_PAYMENT_PENDING, "Payment Pending"),
    (RENEWAL_STAGE_APPROVED, "Approved"),
    (RENEWAL_STAGE_RELEASED, "Released"),
    (RENEWAL_STAGE_LAPSED, "Lapsed"),
]

RENEWAL_PAYMENT_PAID = "paid"
RENEWAL_PAYMENT_UNPAID = "unpaid"
RENEWAL_PAYMENT_PARTIAL = "partial"

RENEWAL_PAYMENT_CHOICES = [
    (RENEWAL_PAYMENT_PAID, "Paid"),
    (RENEWAL_PAYMENT_UNPAID, "Unpaid"),
    (RENEWAL_PAYMENT_PARTIAL, "Partial"),
]

COMPLAINT_STATUS_PENDING = "pending"
COMPLAINT_STATUS_INVESTIGATING = "investigating"
COMPLAINT_STATUS_RESOLVED = "resolved"
COMPLAINT_STATUS_REJECTED = "rejected"

COMPLAINT_STATUS_CHOICES = [
    (COMPLAINT_STATUS_PENDING, "Pending"),
    (COMPLAINT_STATUS_INVESTIGATING, "Under Investigation"),
    (COMPLAINT_STATUS_RESOLVED, "Resolved"),
    (COMPLAINT_STATUS_REJECTED, "Rejected"),
]

COMPLAINT_PRIORITY_LOW = "low"
COMPLAINT_PRIORITY_MEDIUM = "medium"
COMPLAINT_PRIORITY_HIGH = "high"

COMPLAINT_PRIORITY_CHOICES = [
    (COMPLAINT_PRIORITY_LOW, "Low"),
    (COMPLAINT_PRIORITY_MEDIUM, "Medium"),
    (COMPLAINT_PRIORITY_HIGH, "High"),
]


class SanitaryBusinessType(models.Model):
    name = models.CharField(max_length=160, unique=True)
    inspection_frequency = models.CharField(
        max_length=20,
        choices=SANITARY_FREQUENCY_CHOICES,
        default=SANITARY_FREQUENCY_MONTHLY,
    )
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SanitaryRequirement(models.Model):
    business_type = models.ForeignKey(
        SanitaryBusinessType,
        on_delete=models.CASCADE,
        related_name="requirements",
    )
    permit_size = models.CharField(
        max_length=20,
        choices=SANITARY_PERMIT_SIZE_CHOICES,
    )
    requirement_name = models.CharField(max_length=180)
    is_required = models.BooleanField(default=True)

    class Meta:
        ordering = ["business_type__name", "permit_size", "id"]
        unique_together = ("business_type", "permit_size", "requirement_name")

    def __str__(self):
        return (
            f"{self.business_type} - "
            f"{self.get_permit_size_display()} - "
            f"{self.requirement_name}"
        )


class SanitaryEstablishment(models.Model):
    business_name = models.CharField(max_length=180)
    owner_name = models.CharField(max_length=160)
    business_type = models.ForeignKey(
        SanitaryBusinessType,
        on_delete=models.PROTECT,
        related_name="establishments",
    )
    permit_size = models.CharField(
        max_length=20,
        choices=SANITARY_PERMIT_SIZE_CHOICES,
        default=SANITARY_PERMIT_SIZE_SP,
    )
    barangay = models.CharField(max_length=120)
    address = models.CharField(max_length=240)
    sitio = models.CharField(max_length=120, blank=True, default="", db_default="")
    contact_number = models.CharField(max_length=60, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sanitary_establishments",
    )

    has_permit = models.BooleanField(default=True)
    permit_number = models.CharField(max_length=80, blank=True)
    permit_issued_date = models.DateField(null=True, blank=True)
    permit_expiry_date = models.DateField(null=True, blank=True)

    compliance_status = models.CharField(
        max_length=30,
        choices=SANITARY_STATUS_CHOICES,
        default=SANITARY_STATUS_NOT_YET_INSPECTED,
    )
    permit_status = models.CharField(
        max_length=30,
        choices=PERMIT_STATUS_CHOICES,
        default=PERMIT_STATUS_ACTIVE,
    )
    # An explicitly recorded enforcement action, independent of inspection
    # findings and permit standing. Historical records remain unclassified.
    enforcement_stage = models.CharField(
        max_length=30, choices=ENFORCEMENT_STAGE_CHOICES, blank=True, default="",
    )

    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    location_source = models.CharField(max_length=24, choices=LOCATION_SOURCE_CHOICES,
                                       default="unknown", db_default="unknown", editable=False)
    location_accuracy_m = models.FloatField(null=True, blank=True, editable=False)
    location_captured_at = models.DateTimeField(null=True, blank=True, editable=False)
    location_reported_mock = models.BooleanField(null=True, blank=True, editable=False)
    sitio_reference = models.ForeignKey(Sitio, null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="+")
    sitio_source = models.CharField(max_length=16, choices=SITIO_SOURCE_CHOICES,
                                   default="unknown", db_default="unknown", editable=False)

    # The owner's private tracking code (MBN-XXXX-XXXX) is shown once, on the
    # printed Owner's Slip; only its HMAC-SHA256 is kept. Printing a new slip
    # replaces it, so the old code stops working. NULL: no slip issued yet.
    tracking_code_hash = models.CharField(max_length=64, null=True, blank=True, unique=True)
    tracking_code_issued_at = models.DateTimeField(null=True, blank=True)
    tracking_code_issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    # The same code, Fernet-encrypted with TRACKING_CODE_ENCRYPTION_KEY, so staff
    # can reprint the slip (SAN-25a). Never in a form, serializer or log
    # (editable=False keeps it out of ModelForms/admin). NULL: not reprintable.
    tracking_code_encrypted = models.TextField(null=True, blank=True, editable=False)

    # Explicit staff link to the Tourism resort this establishment represents
    # (Tourism-Sanitation Phase 2: storage only; nothing writes or exposes it yet).
    # One resort per establishment and vice versa; a linked resort cannot be
    # deleted. A link never implies a permit or sanitation compliance.
    tourism_resort = models.OneToOneField(
        "Resort",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sanitation_establishment",
    )
    tourism_linked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    tourism_linked_at = models.DateTimeField(null=True, blank=True)

    # Archive instead of delete (data is never deleted). Written only by the archive /
    # unarchive endpoints; an archived record is read-only and left out of current
    # lists and counts, while its history stays viewable. db_default so a row inserted
    # by the previous backend during the deploy is not archived.
    is_archived = models.BooleanField(default=False, db_default=False, editable=False)
    archived_at = models.DateTimeField(null=True, blank=True, editable=False)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
    )
    archive_reason = models.TextField(blank=True, default="", db_default="", editable=False)

    remarks = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        constraints = [
            # Link provenance cannot outlive the link (unlinking clears all three).
            models.CheckConstraint(
                condition=models.Q(tourism_resort__isnull=False)
                | models.Q(tourism_linked_by__isnull=True, tourism_linked_at__isnull=True),
                name="san_est_tourism_link_provenance",
            ),
        ]
        indexes = [
            models.Index(fields=["barangay"], name="san_est_barangay_idx"),
            models.Index(fields=["business_type", "compliance_status"], name="san_est_type_status_idx"),
            models.Index(fields=["permit_status"], name="san_est_permit_idx"),
            models.Index(fields=["compliance_status"], name="san_est_compliance_idx"),
            models.Index(fields=["updated_at"], name="san_est_updated_idx"),
            models.Index(fields=["is_archived"], name="san_est_archived_idx"),
        ]

    def __str__(self):
        return self.business_name

    def save(self, *args, **kwargs):
        using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            if self.pk:
                current = type(self).objects.using(using).select_for_update().filter(pk=self.pk).first()
                if current is not None and current.enforcement_stage == "suspension":
                    # Internal workflows may hold an instance loaded before
                    # issuance. Preserve the locked database decision, not that
                    # stale instance's stage or proposed permit reactivation.
                    self.enforcement_stage = "suspension"
                    self.permit_status = PERMIT_STATUS_SUSPENDED
            super().save(*args, **kwargs)

    @property
    def inspection_frequency(self):
        return self.business_type.inspection_frequency


class SanitaryPermitRenewal(models.Model):
    renewal_id = models.CharField(max_length=40, unique=True)
    establishment = models.ForeignKey(
        SanitaryEstablishment,
        on_delete=models.CASCADE,
        related_name="permit_renewals",
    )
    permit_number = models.CharField(max_length=80)
    permit_type = models.CharField(max_length=80, default="Sanitary Permit")
    expiration_date = models.DateField()
    stage = models.CharField(
        max_length=40,
        choices=RENEWAL_STAGE_CHOICES,
        default=RENEWAL_STAGE_NOTICE_SENT,
    )
    progress = models.PositiveIntegerField(default=14)
    renewal_fee = models.DecimalField(max_digits=10, decimal_places=2, default=500)
    payment_status = models.CharField(
        max_length=20,
        choices=RENEWAL_PAYMENT_CHOICES,
        default=RENEWAL_PAYMENT_UNPAID,
    )
    submitted_requirements = models.JSONField(default=list, blank=True)
    inspection_status = models.CharField(max_length=160, blank=True)
    photo_documentation = models.CharField(max_length=255, blank=True)
    remarks = models.TextField(blank=True)
    released_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["expiration_date", "renewal_id"]
        indexes = [
            models.Index(fields=["stage", "expiration_date"], name="san_ren_stage_exp_idx"),
            models.Index(fields=["payment_status", "expiration_date"], name="san_ren_pay_exp_idx"),
            models.Index(fields=["establishment", "expiration_date"], name="san_ren_est_exp_idx"),
        ]

    def __str__(self):
        return f"{self.renewal_id} - {self.establishment.business_name}"


def complaint_coordinates_usable(latitude, longitude):
    """Use the existing nonzero location convention; never infer provenance."""
    return all(isinstance(value, (int, float)) and not isinstance(value, bool)
               and math.isfinite(value) and 0.001 <= abs(value) <= bound
               for value, bound in ((latitude, 90), (longitude, 180)))


class SanitaryComplaint(models.Model):
    complaint_id = models.CharField(max_length=40, unique=True)
    establishment = models.ForeignKey(
        SanitaryEstablishment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="complaints",
    )
    complainant_name = models.CharField(max_length=160, blank=True)
    contact_number = models.CharField(max_length=60, blank=True)
    category = models.CharField(max_length=120)
    barangay = models.CharField(max_length=120)
    # Where the reporter says the problem is (street, landmark, purok).
    location_address = models.CharField(max_length=255, blank=True, default="")
    # One id per filled-in public report form, so a resend (e.g. after a
    # timeout) returns the existing report instead of creating another.
    client_submission_id = models.CharField(
        max_length=64, null=True, blank=True, unique=True
    )
    reported_date = models.DateField()
    status = models.CharField(
        max_length=30,
        choices=COMPLAINT_STATUS_CHOICES,
        default=COMPLAINT_STATUS_PENDING,
    )
    priority = models.CharField(
        max_length=20,
        choices=COMPLAINT_PRIORITY_CHOICES,
        default=COMPLAINT_PRIORITY_MEDIUM,
    )
    description = models.TextField()
    photo_documentation = models.TextField(blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    location_source = models.CharField(
        max_length=24, default="unknown", editable=False,
        choices=[("unknown", "Unknown"), ("reporter_provided", "Reporter-provided"),
                 ("staff_provided", "Staff-provided"), ("barangay_approximate", "Barangay approximation")],
    )
    assigned_inspector = models.CharField(max_length=160, blank=True)
    inspection_scheduled_date = models.DateField(null=True, blank=True)
    inspection_scheduled_time = models.TimeField(null=True, blank=True)
    inspection_schedule_note = models.TextField(blank=True)
    inspection_notify_reporter = models.BooleanField(default=True)
    action_taken = models.TextField(blank=True)
    resolved_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-reported_date", "-id"]
        indexes = [
            models.Index(fields=["status", "priority"], name="san_comp_status_pri_idx"),
            models.Index(fields=["barangay", "status"], name="san_comp_brgy_status_idx"),
            models.Index(fields=["establishment", "status"], name="san_comp_est_status_idx"),
            models.Index(fields=["reported_date"], name="san_comp_reported_idx"),
            models.Index(fields=["inspection_scheduled_date"], name="san_comp_sched_idx"),
        ]

    def __str__(self):
        target = self.establishment.business_name if self.establishment_id else self.barangay
        return f"{self.complaint_id} - {target}"

    @property
    def map_location_eligible(self):
        return (self.location_source in {"reporter_provided", "staff_provided"}
                and complaint_coordinates_usable(self.latitude, self.longitude))

    def save(self, *args, **kwargs):
        coordinate_write = self._state.adding
        update_fields = kwargs.get("update_fields")
        if not coordinate_write and (update_fields is None or
                                     {"latitude", "longitude"}.intersection(update_fields)):
            using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            previous = type(self).objects.using(using).filter(pk=self.pk).values_list(
                "latitude", "longitude").first()
            coordinate_write = previous is not None and previous != (self.latitude, self.longitude)
        # Never manufacture a new location during an unrelated legacy edit.
        if coordinate_write and (self.latitude is None or self.longitude is None or
                                 abs(self.latitude) < 0.001 or abs(self.longitude) < 0.001):
            self.latitude, self.longitude = resolve_barangay_coordinates(self.barangay)
            self.location_source = "barangay_approximate"
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {"latitude", "longitude", "location_source"}
        super().save(*args, **kwargs)


class SanitaryInspection(models.Model):
    establishment = models.ForeignKey(
        SanitaryEstablishment,
        on_delete=models.CASCADE,
        related_name="inspections",
    )
    inspector_name = models.CharField(max_length=160)
    inspection_date = models.DateField()
    next_due_date = models.DateField(null=True, blank=True)

    findings = models.TextField(blank=True)
    remarks = models.TextField(blank=True)

    status_after_inspection = models.CharField(
        max_length=30,
        choices=SANITARY_INSPECTION_RESULT_CHOICES,
        default=SANITARY_STATUS_GOOD,
    )

    photo_documentation = models.CharField(max_length=255, blank=True)
    is_draft = models.BooleanField(default=False)
    # Server time, set once on finalization. NULL: a draft, or finalized before
    # 0083 (readers use COALESCE(finalized_at, created_at)).
    finalized_at = models.DateTimeField(null=True, blank=True, editable=False)
    # The current inspection the client pre-filled from (SAN-28 B5). NULL: none, or the
    # client sent none (an older client). Checked again when a draft is finalized.
    base_inspection = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
    )
    # NULL FK + False is unknown legacy provenance; NULL FK + True is known empty.
    base_inspection_known_empty = models.BooleanField(default=False, editable=False)
    # NULL means unknown, whereas a captured empty requirements list is known empty.
    expected_requirement_catalogue = models.JSONField(null=True, blank=True, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-inspection_date", "establishment__business_name"]
        indexes = [
            models.Index(fields=["establishment", "inspection_date"], name="san_insp_est_date_idx"),
            models.Index(fields=["next_due_date"], name="san_insp_due_idx"),
            models.Index(fields=["status_after_inspection"], name="san_insp_status_idx"),
        ]

    def __str__(self):
        return f"{self.establishment.business_name} - {self.inspection_date}"


class SanitaryInspectionChecklistItem(models.Model):
    inspection = models.ForeignKey(
        SanitaryInspection,
        on_delete=models.CASCADE,
        related_name="checklist_items",
    )
    requirement_name = models.CharField(max_length=180)
    is_complied = models.BooleanField(default=False)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["requirement_name"]

    def __str__(self):
        return f"{self.inspection} - {self.requirement_name}"


# ============================================================
# HOUSEHOLD SANITATION MODULE MODELS
# ============================================================

HOUSEHOLD_WATER_LEVEL_1 = "level_1"
HOUSEHOLD_WATER_LEVEL_2 = "level_2"
HOUSEHOLD_WATER_LEVEL_3 = "level_3"

HOUSEHOLD_WATER_LEVEL_CHOICES = [
    (HOUSEHOLD_WATER_LEVEL_1, "Level I"),
    (HOUSEHOLD_WATER_LEVEL_2, "Level II"),
    (HOUSEHOLD_WATER_LEVEL_3, "Level III"),
]

HOUSEHOLD_TOILET_WATER_SEALED = "water_sealed"
HOUSEHOLD_TOILET_POUR_FLUSH = "pour_flush"
HOUSEHOLD_TOILET_PIT_LATRINE = "pit_latrine"
HOUSEHOLD_TOILET_NONE = "none"

HOUSEHOLD_TOILET_CHOICES = [
    (HOUSEHOLD_TOILET_WATER_SEALED, "Water-Sealed"),
    (HOUSEHOLD_TOILET_POUR_FLUSH, "Pour-Flush"),
    (HOUSEHOLD_TOILET_PIT_LATRINE, "Pit Latrine"),
    (HOUSEHOLD_TOILET_NONE, "None"),
]

HOUSEHOLD_SEPTIC_TANK = "septic_tank"
HOUSEHOLD_SEPTIC_BOTTOMLESS = "bottomless"
HOUSEHOLD_SEPTIC_VAULT_SEALED = "vault_sealed"

HOUSEHOLD_SEPTIC_CHOICES = [
    (HOUSEHOLD_SEPTIC_TANK, "Septic tank"),
    (HOUSEHOLD_SEPTIC_BOTTOMLESS, "Bottomless"),
    (HOUSEHOLD_SEPTIC_VAULT_SEALED, "Vault-sealed"),
]

HOUSEHOLD_WASTE_COLLECTED = "collected"
HOUSEHOLD_WASTE_COMPOSTED = "composted"
HOUSEHOLD_WASTE_BURNED = "burned"
HOUSEHOLD_WASTE_DUMPED = "dumped"

HOUSEHOLD_WASTE_CHOICES = [
    (HOUSEHOLD_WASTE_COLLECTED, "Collected by LGU"),
    (HOUSEHOLD_WASTE_COMPOSTED, "Composted"),
    (HOUSEHOLD_WASTE_BURNED, "Burned"),
    (HOUSEHOLD_WASTE_DUMPED, "Dumped"),
]

HOUSEHOLD_STATUS_GOOD = "good_standing"
HOUSEHOLD_STATUS_FOR_COMPLETION = "for_completion"
HOUSEHOLD_STATUS_VIOLATION = "violation"

HOUSEHOLD_STATUS_CHOICES = [
    (HOUSEHOLD_STATUS_GOOD, "Good Standing"),
    (HOUSEHOLD_STATUS_FOR_COMPLETION, "For Completion"),
    (HOUSEHOLD_STATUS_VIOLATION, "Violation"),
]


def compute_household_status(toilet_type, water_level, waste_disposal):
    """The household status, derived from the survey answers on EVERY save (owner decision before the
    defense, 2026-12-05: the status is automatic again on web and mobile; any status a client sends is
    ignored). The web form previews it with the same rule (householdStatusRule.fixture.json is the
    shared table both sides are tested against).

    violation when the toilet is None (or a legacy water level "none") or the waste is Dumped; otherwise
    a score of toilet (Water-Sealed 3, Pour-Flush 2, Pit Latrine 1) + water (Level III 3, Level II 2,
    Level I 1) + waste (Collected 3, Composted 2, Burned 1): 7-9 good_standing (for_completion with a
    Pit Latrine), 4-6 for_completion, below 4 violation."""
    toilet_score = {"water_sealed": 3, "pour_flush": 2, "pit_latrine": 1, "none": 0}.get(toilet_type, 0)
    water_score = {"level_3": 3, "level_2": 2, "level_1": 1, "none": 0}.get(water_level, 0)
    waste_score = {"collected": 3, "composted": 2, "burned": 1, "dumped": 0}.get(waste_disposal, 0)
    total_score = toilet_score + water_score + waste_score

    if toilet_type == "none" or water_level == "none" or waste_disposal == "dumped":
        return "violation"
    if 7 <= total_score <= 9:
        return "for_completion" if toilet_type == "pit_latrine" else "good_standing"
    if 4 <= total_score <= 6:
        return "for_completion"
    return "violation"


class HouseholdSanitationRecord(models.Model):
    household_code = models.CharField(max_length=30, unique=True)
    household_head = models.CharField(max_length=160)
    barangay = models.CharField(max_length=120)
    address = models.CharField(max_length=240, blank=True)
    house_number = models.CharField(max_length=120, blank=True, default="")
    sitio = models.CharField(max_length=120, blank=True, default="")

    male_count = models.PositiveIntegerField(default=0)
    female_count = models.PositiveIntegerField(default=0)

    toilet_type = models.CharField(
        max_length=30,
        choices=HOUSEHOLD_TOILET_CHOICES,
        default=HOUSEHOLD_TOILET_WATER_SEALED,
    )
    septic_tank_type = models.CharField(
        max_length=30,
        choices=HOUSEHOLD_SEPTIC_CHOICES,
        null=True,
        blank=True,
    )
    water_level = models.CharField(
        max_length=30,
        choices=HOUSEHOLD_WATER_LEVEL_CHOICES,
        default=HOUSEHOLD_WATER_LEVEL_3,
    )
    water_source = models.CharField(max_length=120, blank=True)

    waste_disposal = models.CharField(
        max_length=30,
        choices=HOUSEHOLD_WASTE_CHOICES,
        default=HOUSEHOLD_WASTE_COLLECTED,
    )

    status = models.CharField(
        max_length=30,
        choices=HOUSEHOLD_STATUS_CHOICES,
        default=HOUSEHOLD_STATUS_GOOD,
    )

    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    location_source = models.CharField(max_length=24, choices=LOCATION_SOURCE_CHOICES,
                                       default="unknown", db_default="unknown", editable=False)
    location_accuracy_m = models.FloatField(null=True, blank=True, editable=False)
    location_captured_at = models.DateTimeField(null=True, blank=True, editable=False)
    location_reported_mock = models.BooleanField(null=True, blank=True, editable=False)
    sitio_reference = models.ForeignKey(Sitio, null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="+")
    sitio_source = models.CharField(max_length=16, choices=SITIO_SOURCE_CHOICES,
                                   default="unknown", db_default="unknown", editable=False)

    remarks = models.TextField(blank=True)
    last_survey_date = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["barangay", "household_head"]
        indexes = [
            models.Index(fields=["barangay", "status"], name="hh_san_brgy_status_idx"),
            models.Index(fields=["status"], name="hh_san_status_idx"),
            models.Index(fields=["last_survey_date"], name="hh_san_survey_idx"),
        ]

    def __str__(self):
        return f"{self.household_code} - {self.household_head}"

    def save(self, *args, **kwargs):
        # Automatic on every create and update (owner decision before the defense). Rows are not
        # rewritten until they are saved again.
        self.status = compute_household_status(self.toilet_type, self.water_level, self.waste_disposal)

        # Household coordinates are supplied locations; missing values stay unmapped.
        super().save(*args, **kwargs)

    @property
    def total_members(self):
        return self.male_count + self.female_count


# ============================================================
class PhotoStorageProvider(models.TextChoices):
    UNKNOWN = 'UNKNOWN', 'Unknown (unclassified)'
    S3 = 'S3', 'Explicit S3 target'
    NATIVE = 'NATIVE', 'Native creation attempt'


# Credential-free HTTPS DNS endpoints supported by the private S3 adapter.
# Port 1..65535 is optional; arbitrary paths, userinfo, queries and fragments are not.
PHOTO_S3_ENDPOINT_PATTERN = (
    r'\Ahttps://[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?'
    r'(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+'
    r'(?::(?:[1-9][0-9]{0,3}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5]))?'
    r'(?:/storage/v1/s3|/)?\Z'
)
PHOTO_S3_BUCKET_PATTERN = r'\A[a-z0-9][a-z0-9-]{1,61}[a-z0-9]\Z'
PHOTO_S3_REGION_PATTERN = r'\A[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z'


class FrontPhotoProvenanceQuerySet(models.QuerySet):
    def update(self, **kwargs):
        protected = {'storage_provider', 's3_endpoint', 's3_bucket', 's3_region', 'native_attempt',
                     'native_attempt_id', 'object_key', 'household', 'household_id', 'establishment', 'establishment_id'}
        if protected.intersection(kwargs):
            raise ValidationError('Photo identity/provenance changes require a validated transactional save.')
        return super().update(**kwargs)

    def bulk_create(self, objs, **kwargs):
        objs = list(objs)
        for obj in objs:
            if obj.storage_provider == PhotoStorageProvider.NATIVE or obj.native_attempt_id is not None:
                raise ValidationError('Native photo binding requires a validated transactional save.')
            obj.full_clean(validate_unique=False, validate_constraints=False)
        if kwargs.get('update_conflicts'):
            raise ValidationError('Photo provenance cannot be updated through a bulk upsert.')
        return super().bulk_create(objs, **kwargs)


class FrontPhotoProvenance(models.Model):
    """Explicit binding only. UNKNOWN does not identify S3 or authorize a read.

    No classification, resolver activation or provider access occurs here.
    Cross-table checks run while the native attempt and current link are locked.
    Raw SQL remains a trusted database boundary; future readers must revalidate.
    """
    storage_provider = models.CharField(max_length=16, choices=PhotoStorageProvider.choices,
                                        default=PhotoStorageProvider.UNKNOWN, editable=False)
    s3_endpoint = models.URLField(max_length=500, null=True, blank=True, editable=False,
                                  validators=[RegexValidator(PHOTO_S3_ENDPOINT_PATTERN)])
    s3_bucket = models.CharField(max_length=63, null=True, blank=True, editable=False,
                                validators=[RegexValidator(PHOTO_S3_BUCKET_PATTERN)])
    s3_region = models.CharField(max_length=63, null=True, blank=True, editable=False,
                                validators=[RegexValidator(PHOTO_S3_REGION_PATTERN)])
    native_attempt = models.OneToOneField('NativePhotoAttempt', on_delete=models.PROTECT, null=True,
        blank=True, editable=False, related_name='%(app_label)s_%(class)s_source')
    objects = FrontPhotoProvenanceQuerySet.as_manager()

    def _native_binding(self, using, *, lock=False):
        rows = NativePhotoAttempt.objects.using(using)
        if lock:
            rows = rows.select_for_update()
        attempt = rows.only('id', 'owner_kind', 'owner_record_id', 'object_key', 'state').filter(pk=self.native_attempt_id).first()
        if (attempt is None or attempt.owner_kind != self._provenance_owner_field
                or attempt.owner_record_id != getattr(self, self._provenance_owner_field + '_id', None)
                or attempt.object_key != self.object_key or attempt.state != NativePhotoAttempt.State.LINKED):
            raise ValidationError({'native_attempt': 'Native attempt does not match this linked photo.'})
        other = EstablishmentFrontPhoto if self._provenance_owner_field == 'household' else HouseholdFrontPhoto
        if other.objects.using(using).filter(native_attempt_id=attempt.pk).exists():
            raise ValidationError({'native_attempt': 'Native attempt is already assigned to another photo kind.'})

    def clean(self):
        super().clean()
        target = (self.s3_endpoint, self.s3_bucket, self.s3_region)
        if self.storage_provider == PhotoStorageProvider.UNKNOWN:
            valid = self.native_attempt_id is None and all(value is None for value in target)
        elif self.storage_provider == PhotoStorageProvider.S3:
            valid = self.native_attempt_id is None and all(isinstance(value, str) and value for value in target)
        elif self.storage_provider == PhotoStorageProvider.NATIVE:
            valid = self.native_attempt_id is not None and all(value is None for value in target)
            if valid:
                self._native_binding(self._state.db or router.db_for_write(type(self), instance=self))
        else:
            valid = False
        if not valid:
            raise ValidationError('Photo provider and target binding are incomplete or contradictory.')

    def save(self, *args, **kwargs):
        using = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            if self.storage_provider == PhotoStorageProvider.NATIVE:
                self._native_binding(using, lock=True)
            if self.pk is not None:
                previous = type(self).objects.using(using).select_for_update().filter(pk=self.pk).first()
                selected = kwargs.get('update_fields')
                if previous is not None and selected is not None:
                    selected = set(selected)
                    fields = ['storage_provider', 's3_endpoint', 's3_bucket', 's3_region',
                              'native_attempt', 'object_key', self._provenance_owner_field]
                    for name in fields:
                        field = self._meta.get_field(name)
                        if (getattr(previous, field.attname) != getattr(self, field.attname)
                                and not {field.name, field.attname}.intersection(selected)):
                            raise ValidationError('Partial save would omit a photo identity/provenance change.')
            self.full_clean()
            return super().save(*args, **kwargs)

    class Meta:
        abstract = True
        constraints = [models.CheckConstraint(condition=(
            models.Q(storage_provider='UNKNOWN', native_attempt__isnull=True,
                     s3_endpoint__isnull=True, s3_bucket__isnull=True, s3_region__isnull=True)
            | models.Q(storage_provider='S3', native_attempt__isnull=True,
                       s3_endpoint__isnull=False, s3_bucket__isnull=False, s3_region__isnull=False,
                       s3_endpoint__regex=PHOTO_S3_ENDPOINT_PATTERN, s3_bucket__regex=PHOTO_S3_BUCKET_PATTERN,
                       s3_region__regex=PHOTO_S3_REGION_PATTERN)
            | models.Q(storage_provider='NATIVE', native_attempt__isnull=False,
                       s3_endpoint__isnull=True, s3_bucket__isnull=True, s3_region__isnull=True)),
            name='%(app_label)s_%(class)s_provenance')]


class HouseholdFrontPhoto(FrontPhotoProvenance):
    """Private server-owned linkage, separate from ordinary household writes."""
    _provenance_owner_field = 'household'
    household = models.OneToOneField(
        HouseholdSanitationRecord, on_delete=models.CASCADE, related_name='front_photo',
    )
    object_key = models.CharField(max_length=200, unique=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)


class HouseholdPhotoCleanup(models.Model):
    """Durable object receipt; never exposed by a household serializer.

    Created before upload. ready=False receipts require operator reconciliation
    after an interrupted process; they must not be deleted while upload is live.
    """
    object_key = models.CharField(max_length=200, unique=True, editable=False)
    ready = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class EstablishmentFrontPhoto(FrontPhotoProvenance):
    """One current private front photo per establishment; never serialized.

    PROTECT mirrors establishment retention; separate from inspection records.
    """
    _provenance_owner_field = 'establishment'
    establishment = models.OneToOneField(
        SanitaryEstablishment, on_delete=models.PROTECT, related_name='front_photo',
    )
    object_key = models.CharField(max_length=200, unique=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)


class EstablishmentPhotoCleanup(models.Model):
    """Durable object receipt for establishment photos (same rules as households)."""
    object_key = models.CharField(max_length=200, unique=True, editable=False)
    ready = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class NativePhotoOwnerKind(models.TextChoices):
    HOUSEHOLD = 'household', 'Household'
    ESTABLISHMENT = 'establishment', 'Establishment'


class NativePhotoAttemptState(models.TextChoices):
    PREPARED = 'PREPARED', 'Prepared (object presence uncertain)'
    IN_FLIGHT = 'IN_FLIGHT', 'In flight (object presence uncertain)'
    CREATED_UNLINKED = 'CREATED_UNLINKED', 'Creation acknowledged, unlinked'
    LINKED = 'LINKED', 'Linked'
    CONFLICT = 'CONFLICT', 'Conflict'
    AMBIGUOUS = 'AMBIGUOUS', 'Ambiguous'
    UNAVAILABLE = 'UNAVAILABLE', 'Unavailable'
    AUTHORIZATION_FAILURE = 'AUTHORIZATION_FAILURE', 'Authorization failure'
    SAFETY_FAILURE = 'SAFETY_FAILURE', 'Safety failure'
    RETIRED_HELD = 'RETIRED_HELD', 'Retired, retained without deletion'
    CLOSED_WITHOUT_DELETION = 'CLOSED_WITHOUT_DELETION', 'Closed without deletion'


class NativePhotoAttemptDiagnostic(models.TextChoices):
    ACKNOWLEDGED = 'ACKNOWLEDGED', 'Acknowledged'
    EXISTING_PATH = 'EXISTING_PATH', 'Existing path'
    INVALID_REQUEST = 'INVALID_REQUEST', 'Invalid request'
    KEY_REUSE = 'KEY_REUSE', 'Key reuse'
    TRANSPORT_UNCERTAIN = 'TRANSPORT_UNCERTAIN', 'Transport uncertain'
    PROVIDER_UNCERTAIN = 'PROVIDER_UNCERTAIN', 'Provider uncertain'
    PROVIDER_UNAVAILABLE = 'PROVIDER_UNAVAILABLE', 'Provider unavailable'
    AUTHORIZATION_DENIED = 'AUTHORIZATION_DENIED', 'Authorization denied'
    REDIRECT_REFUSED = 'REDIRECT_REFUSED', 'Redirect refused'
    RESPONSE_BOUND = 'RESPONSE_BOUND', 'Response bound exceeded'
    ACKNOWLEDGMENT_MISMATCH = 'ACKNOWLEDGMENT_MISMATCH', 'Acknowledgment mismatch'
    INTERRUPTED = 'INTERRUPTED', 'Interrupted, requires reconciliation'
    LINK_FAILED = 'LINK_FAILED', 'Link failed'
    AWAITING_REVIEW = 'AWAITING_REVIEW', 'Awaiting review'


class NativePhotoAttempt(models.Model):
    """Durable native-upload evidence, not a cleanup authorization.

    No owner FK: the identity snapshot survives removal of its source record.
    PREPARED/IN_FLIGHT never establish remote absence after interruption.
    This schema records observations; it does not enforce workflow transitions,
    prove remote ownership or initiate provider operations in any state.
    """
    OwnerKind = NativePhotoOwnerKind
    State = NativePhotoAttemptState
    Diagnostic = NativePhotoAttemptDiagnostic

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_kind = models.CharField(max_length=16, choices=NativePhotoOwnerKind.choices, editable=False)
    owner_record_id = models.PositiveBigIntegerField(validators=[MinValueValidator(1)], editable=False)
    project_ref = models.CharField(max_length=20, editable=False,
                                   validators=[RegexValidator(r'\A[a-z0-9]{20}\Z')])
    bucket = models.CharField(max_length=63, editable=False,
                             validators=[RegexValidator(r'\A[a-z0-9][a-z0-9-]{1,61}[a-z0-9]\Z')])
    object_key = models.CharField(max_length=200, editable=False, validators=[RegexValidator(
        r'\Aprofile-photos/(households|establishments)/[1-9][0-9]{0,18}/[0-9a-f]{32}\.(jpg|png)\Z')])
    state = models.CharField(max_length=32, choices=NativePhotoAttemptState.choices,
                             default=NativePhotoAttemptState.PREPARED)
    diagnostic = models.CharField(max_length=48, choices=NativePhotoAttemptDiagnostic.choices, blank=True, default='')
    revision = models.PositiveBigIntegerField(default=0, validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='reviewed_native_photo_attempts')
    reviewed_at = models.DateTimeField(null=True, blank=True)

    @property
    def deletion_authorized(self):
        return False

    def clean(self):
        super().clean()
        folders = {NativePhotoOwnerKind.HOUSEHOLD: 'households',
                   NativePhotoOwnerKind.ESTABLISHMENT: 'establishments'}
        if self.owner_kind in folders and self.owner_record_id is not None:
            prefix = f'profile-photos/{folders[self.owner_kind]}/{self.owner_record_id}/'
            if not isinstance(self.object_key, str) or not self.object_key.startswith(prefix):
                raise ValidationError({'object_key': 'Object key must match the owner identity snapshot.'})

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['project_ref', 'bucket', 'object_key'], name='native_attempt_target_unique'),
            models.CheckConstraint(condition=models.Q(owner_record_id__gt=0), name='native_attempt_owner_positive'),
            models.CheckConstraint(condition=models.Q(revision__gte=0), name='native_attempt_revision_nonneg'),
            models.CheckConstraint(condition=models.Q(owner_kind__in=NativePhotoOwnerKind.values), name='native_attempt_owner_kind'),
            models.CheckConstraint(condition=models.Q(state__in=NativePhotoAttemptState.values), name='native_attempt_state'),
            models.CheckConstraint(condition=models.Q(diagnostic__in=[''] + NativePhotoAttemptDiagnostic.values), name='native_attempt_diagnostic'),
            models.CheckConstraint(condition=models.Q(project_ref__regex=r'\A[a-z0-9]{20}\Z'), name='native_attempt_project'),
            models.CheckConstraint(condition=models.Q(bucket__regex=r'\A[a-z0-9][a-z0-9-]{1,61}[a-z0-9]\Z'), name='native_attempt_bucket'),
            models.CheckConstraint(condition=(
                models.Q(owner_kind='household', object_key__regex=Concat(
                    models.Value(r'\Aprofile-photos/households/'), Cast('owner_record_id', models.CharField()),
                    models.Value(r'/[0-9a-f]{32}\.(jpg|png)\Z')))
                | models.Q(owner_kind='establishment', object_key__regex=Concat(
                    models.Value(r'\Aprofile-photos/establishments/'), Cast('owner_record_id', models.CharField()),
                    models.Value(r'/[0-9a-f]{32}\.(jpg|png)\Z')))), name='native_attempt_owner_key'),
            models.CheckConstraint(condition=(models.Q(reviewed_by__isnull=True) | models.Q(reviewed_at__isnull=False)),
                                   name='native_attempt_review_timestamp'),
        ]
        indexes = [
            models.Index(fields=['state', 'created_at'], name='native_attempt_state_created'),
            models.Index(fields=['owner_kind', 'owner_record_id', 'created_at'], name='native_attempt_owner_created'),
        ]


# NOTIFICATION MODULE MODELS
# ============================================================

NOTIFICATION_TYPE_PERMIT_DUE = "permit_due"
NOTIFICATION_TYPE_INSPECTION_DUE = "inspection_due"
NOTIFICATION_TYPE_VIOLATION_ALERT = "violation_alert"
NOTIFICATION_TYPE_PUBLIC_ADVISORY = "public_advisory"
NOTIFICATION_TYPE_SYSTEM = "system"
# For the staff of the Tourism module (admin and tourism): a visit was registered, a review was sent. One row for each person who is told.
NOTIFICATION_TYPE_NEW_REGISTRATION = "new_registration"
NOTIFICATION_TYPE_NEW_FEEDBACK = "new_feedback"

NOTIFICATION_TYPE_CHOICES = [
    (NOTIFICATION_TYPE_PERMIT_DUE, "Permit Due"),
    (NOTIFICATION_TYPE_INSPECTION_DUE, "Inspection Due"),
    (NOTIFICATION_TYPE_VIOLATION_ALERT, "Violation Alert"),
    (NOTIFICATION_TYPE_PUBLIC_ADVISORY, "Public Advisory"),
    (NOTIFICATION_TYPE_SYSTEM, "System"),
    (NOTIFICATION_TYPE_NEW_REGISTRATION, "New Registration"),
    (NOTIFICATION_TYPE_NEW_FEEDBACK, "New Feedback"),
]

NOTIFICATION_SEVERITY_INFO = "info"
NOTIFICATION_SEVERITY_WARNING = "warning"
NOTIFICATION_SEVERITY_CRITICAL = "critical"

NOTIFICATION_SEVERITY_CHOICES = [
    (NOTIFICATION_SEVERITY_INFO, "Info"),
    (NOTIFICATION_SEVERITY_WARNING, "Warning"),
    (NOTIFICATION_SEVERITY_CRITICAL, "Critical"),
]

NOTIFICATION_MODULE_SANITATION = "sanitation"
NOTIFICATION_MODULE_TOURISM = "tourism"
NOTIFICATION_MODULE_GENERAL = "general"

NOTIFICATION_MODULE_CHOICES = [
    (NOTIFICATION_MODULE_SANITATION, "Sanitation"),
    (NOTIFICATION_MODULE_TOURISM, "Tourism"),
    (NOTIFICATION_MODULE_GENERAL, "General"),
]

NOTIFICATION_AUDIENCE_USER = "user"
NOTIFICATION_AUDIENCE_ROLE = "role"
NOTIFICATION_AUDIENCE_PUBLIC = "public"

NOTIFICATION_AUDIENCE_CHOICES = [
    (NOTIFICATION_AUDIENCE_USER, "User"),
    (NOTIFICATION_AUDIENCE_ROLE, "Role"),
    (NOTIFICATION_AUDIENCE_PUBLIC, "Public"),
]


class Notification(models.Model):
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=30,
        choices=NOTIFICATION_TYPE_CHOICES,
    )
    severity = models.CharField(
        max_length=20,
        choices=NOTIFICATION_SEVERITY_CHOICES,
        default=NOTIFICATION_SEVERITY_INFO,
    )
    module = models.CharField(
        max_length=20,
        choices=NOTIFICATION_MODULE_CHOICES,
    )
    audience_type = models.CharField(
        max_length=20,
        choices=NOTIFICATION_AUDIENCE_CHOICES,
    )
    recipient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    target_role = models.CharField(
        max_length=20,
        choices=USER_ROLE_CHOICES,
        blank=True,
    )
    related_model = models.CharField(max_length=60, blank=True)
    related_object_id = models.CharField(max_length=60, blank=True)
    related_due_date = models.DateField(null=True, blank=True)
    action_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["audience_type", "target_role", "is_read", "-created_at"],
                name="notif_aud_role_read_idx",
            ),
            models.Index(
                fields=["recipient_user", "is_read", "-created_at"],
                name="notif_user_read_idx",
            ),
        ]

    def __str__(self):
        return f"[{self.notification_type}] {self.title}"



TOURISM_THEME_DEFAULT_COLOR = "#2FA34A"
hex_color_validator = RegexValidator(
    regex=r"^#[0-9A-Fa-f]{6}$",
    message="Enter a colour as #RRGGBB.",
)


def default_tourism_saved_colors():
    return [{"hex": TOURISM_THEME_DEFAULT_COLOR, "label": "Original (Green)"}]


class TourismThemeSetting(models.Model):
    """Singleton (pk = 1) holding the admin-chosen tourism theme colour.

    Only the BASE colour is stored. Hover, tint, ink, the chart palette and
    the contrast colour are derived on the client: the base colour stays the
    one source of truth, and the derivation formula can change without a
    migration.
    """

    primary_color = models.CharField(
        max_length=7,
        default=TOURISM_THEME_DEFAULT_COLOR,
        validators=[hex_color_validator],
    )
    mobile_follows_web = models.BooleanField(default=True)
    mobile_primary_color = models.CharField(
        max_length=7,
        blank=True,
        default="",
        validators=[hex_color_validator],
    )
    saved_colors = models.JSONField(default=default_tourism_saved_colors)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tourism_theme_updates",
    )

    def save(self, *args, **kwargs):
        self.pk = 1
        self.primary_color = (self.primary_color or "").upper()
        self.mobile_primary_color = (self.mobile_primary_color or "").upper()
        self.saved_colors = [
            {**item, "hex": str(item.get("hex", "")).upper()} if isinstance(item, dict) else item
            for item in (self.saved_colors or [])
        ]
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        setting, _ = cls.objects.get_or_create(pk=1)
        return setting

    def __str__(self):
        return f"Tourism theme {self.primary_color}"


class EmergencyContact(models.Model):
    """An emergency hotline or help desk the mobile app lists for tourists.

    The app today has four of these written in its code, and that written list
    stays there for good as the fallback (the numbers of an emergency must not
    depend on the internet). This table is what an admin will edit.

    `icon` is the NAME of one of twelve icons, NOT a drawing or a colour: the
    app (and the web page) own the picture and the colour of each name. The
    twelve are listed in docs/MOBILE_CONTACT_ICONS.md. A name the app does not
    know is shown as "other", so a contact never loses its place.
    """

    ICON_RESCUE = "rescue"
    ICON_POLICE = "police"
    ICON_COAST_GUARD = "coast_guard"
    ICON_FIRE = "fire"
    ICON_HOSPITAL = "hospital"
    ICON_AMBULANCE = "ambulance"
    ICON_HELP_DESK = "help_desk"
    ICON_LGU_OFFICE = "lgu_office"
    ICON_POWER = "power"
    ICON_WATER = "water"
    ICON_PORT = "port"
    ICON_OTHER = "other"
    ICON_CHOICES = [
        (ICON_RESCUE, "Rescue"),
        (ICON_POLICE, "Police"),
        (ICON_COAST_GUARD, "Coast Guard"),
        (ICON_FIRE, "Fire"),
        (ICON_HOSPITAL, "Hospital"),
        (ICON_AMBULANCE, "Ambulance"),
        (ICON_HELP_DESK, "Help desk"),
        (ICON_LGU_OFFICE, "LGU office"),
        (ICON_POWER, "Power"),
        (ICON_WATER, "Water"),
        (ICON_PORT, "Port"),
        (ICON_OTHER, "Other"),
    ]

    name = models.CharField(max_length=160)
    # Text, and may hold more than one number ("0998-598-8422 / (042) 784-0123"),
    # as the app shows them today.
    contact_numbers = models.CharField(max_length=300)
    email = models.EmailField(blank=True)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=20, choices=ICON_CHOICES, default=ICON_OTHER)
    display_order = models.PositiveIntegerField(default=0)
    # db_default: a row put in by code that does not know this column is active.
    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return self.name


class BoatCapacityFare(ActiveOption):
    """A tier of the "Boat Capacity and Fare" dropdown (for example
    "1-2 pax (One-Way P1500, Two-way P2000)").

    NOT a reference table in the usual sense: nothing points at it. A record
    keeps the tier as TEXT in TouristRecord.boat_capacity_fare, exactly as it was
    when the record was saved, so editing or retiring a tier here never changes
    a past record, and a record may hold a text that is not listed here (an old
    app, an Excel import). That is why this is not a NamedReference: no foreign
    key, so no manually assigned id, and the order is its own column.

    `name` is the exact text saved on records; 160 is the length of that column.
    No report reads or parses it.
    """

    name = models.CharField(max_length=160)
    display_order = models.PositiveIntegerField(default=0)
    # The people the tier is for, "1-2 pax" -> 1 and 2. NULL only as a safety net
    # (a row the backfill could not read, an old row): the LGU form requires both,
    # the database does not. Nothing reads them yet except the clients that will
    # tie the tier to Total Visitors.
    min_pax = models.PositiveSmallIntegerField(null=True, blank=True)
    max_pax = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["display_order", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(min_pax__isnull=True, max_pax__isnull=True)
                    | models.Q(min_pax__isnull=False, max_pax__isnull=False)
                ),
                name="boat_capacity_fare_pax_both_or_neither",
            ),
            models.CheckConstraint(
                condition=models.Q(min_pax__isnull=True) | models.Q(min_pax__gte=1),
                name="boat_capacity_fare_min_pax_at_least_1",
            ),
            models.CheckConstraint(
                condition=models.Q(min_pax__isnull=True) | models.Q(max_pax__gte=models.F("min_pax")),
                name="boat_capacity_fare_max_pax_not_below_min",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        error = pax_range_error(self.min_pax, self.max_pax)
        if error:
            raise ValidationError({"max_pax" if self.min_pax is not None else "min_pax": error})


# The one place the rule for a tier's people range lives; the model's clean() and
# the tier API both call it.
PAX_MIN_MESSAGE = "The smallest number of people must be 1 or more."
PAX_PAIR_MESSAGE = "Give both the smallest and the largest number of people, or neither."
PAX_ORDER_MESSAGE = "The largest number of people cannot be smaller than the smallest."
PAX_WHOLE_MESSAGE = "The number of people must be a whole number."


def pax_range_error(min_pax, max_pax):
    """-> None when (min_pax, max_pax) is a valid range (both None is allowed:
    the database keeps those as the safety net), else a sentence saying why."""
    if (min_pax is None) != (max_pax is None):
        return PAX_PAIR_MESSAGE
    if min_pax is None:
        return None
    if min_pax < 1:
        return PAX_MIN_MESSAGE
    if max_pax < min_pax:
        return PAX_ORDER_MESSAGE
    return None


class MobileContentItem(models.Model):
    """One card or pillar of the text a tourist reads in the mobile app, in a list
    an admin will edit (Mobile App Content). Two sections share this table because
    their shape is the same:

    * why_visit: the pillars under "Why Visit Mauban, Quezon?" (a 2x2 grid).
    * travel_guide: the guides and the notices of the Travel Guide list.

    `style` is how the APP draws the item, and it is kept so that moving the two
    notices into the same list as the guides changes nothing a visitor sees:
    a "banner" is the blurred strip at the bottom of the Home page, a "tile" is the
    white card. The admin edits one list; the app draws each as it does today.

    `icon` is the NAME of an icon (the app and the web page own the picture and
    the colour of each name), as for EmergencyContact. `short_text` is the line the
    app shows on the item; `full_text` is the long explanation that opens when the
    item is tapped, whether the item is a tile or a banner. With no `full_text` the
    item is not tappable and has no arrow.
    Nothing here is ever deleted: an item is made inactive.
    """

    SECTION_WHY_VISIT = "why_visit"
    SECTION_TRAVEL_GUIDE = "travel_guide"
    SECTION_CHOICES = [
        (SECTION_WHY_VISIT, "Why Visit"),
        (SECTION_TRAVEL_GUIDE, "Travel Guide & Tips"),
    ]

    STYLE_TILE = "tile"
    STYLE_BANNER = "banner"
    STYLE_CHOICES = [
        (STYLE_TILE, "Tile"),
        (STYLE_BANNER, "Banner"),
    ]

    ICON_NAMES = [
        "beach",
        "craft",
        "waterfall",
        "food",
        "boat",
        "festival",
        "receipt",
        "waste",
        "event",
        "eco",
        "info",
    ]
    ICON_CHOICES = [(name, name) for name in ICON_NAMES]

    section = models.CharField(max_length=20, choices=SECTION_CHOICES)
    icon = models.CharField(max_length=20, choices=ICON_CHOICES, default="info")
    title = models.CharField(max_length=160)
    short_text = models.TextField()
    # May be empty: then the item is not tappable.
    full_text = models.TextField(blank=True, default="")
    # db_default: a row inserted by code that does not know this column (the old
    # instance during a deploy) is a tile and is active.
    style = models.CharField(
        max_length=10, choices=STYLE_CHOICES, default=STYLE_TILE, db_default=STYLE_TILE
    )
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        ordering = ["section", "display_order", "id"]

    def __str__(self):
        return f"{self.section}: {self.title}"


class MobileContentBlock(models.Model):
    """A piece of the mobile app's text that exists once and is not a list: the
    welcome banner, the "Why Visit" introduction, the heading of the travel guide,
    the port guide and the place where the environmental fee is paid.

    One row per `key`, put in by a migration. There is no way to add or delete
    one: the app asks for these keys by name. A text may hold {placeholders}; the
    server fills them in before sending (name, fee_regular, fee_discounted,
    fee_office). The amounts of the fee are never typed here: they come from the
    one constant the reports use.
    """

    KEY_WELCOME = "welcome"
    KEY_WHY_VISIT = "why_visit"
    KEY_TRAVEL_GUIDE = "travel_guide"
    KEY_PORT_GUIDE = "port_guide"
    KEY_FEE_OFFICE = "fee_office"
    KEYS = [KEY_WELCOME, KEY_WHY_VISIT, KEY_TRAVEL_GUIDE, KEY_PORT_GUIDE, KEY_FEE_OFFICE]

    key = models.CharField(max_length=40, unique=True)
    title = models.CharField(max_length=160, blank=True, default="")
    subtitle = models.CharField(max_length=300, blank=True, default="")
    body = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.key
