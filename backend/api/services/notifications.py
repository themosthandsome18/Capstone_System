import hashlib
import logging
from datetime import datetime, time, timedelta
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from ..models import (
    ENFORCEMENT_STAGE_CHOICES,
    NOTIFICATION_AUDIENCE_USER,
    NOTIFICATION_MODULE_SANITATION,
    NOTIFICATION_MODULE_TOURISM,
    NOTIFICATION_SEVERITY_CRITICAL,
    NOTIFICATION_SEVERITY_INFO,
    NOTIFICATION_SEVERITY_WARNING,
    NOTIFICATION_TYPE_NEW_FEEDBACK,
    NOTIFICATION_TYPE_NEW_REGISTRATION,
    NOTIFICATION_TYPE_SYSTEM,
    NOTIFICATION_TYPE_VIOLATION_ALERT,
    COMPLAINT_PRIORITY_HIGH,
    SANITARY_STATUS_CHOICES,
    SANITATION_ACCOUNT_ESTABLISHMENT_INSPECTOR,
    SANITATION_ACCOUNT_OFFICE,
    SANITATION_ACCOUNT_TYPE_CHOICES,
    SANITATION_FIELD_ACCOUNT_TYPES,
    HouseholdSanitationRecord,
    Notification,
    ROLE_ADMIN,
    ROLE_SANITATION,
    ROLE_TOURISM,
    UserProfile,
)
from .activity import shorten_label
from .staff_accounts import HEAD_GROUP_NAME

logger = logging.getLogger(__name__)

# Who is told about the Tourism module's news: the system admin and the Tourism Office, equally. Nobody else (not sanitation, not a resort's staff).
TOURISM_NOTICE_ROLES = (ROLE_ADMIN, ROLE_TOURISM)

User = get_user_model()


def notify_staff_users(
    title,
    message,
    notification_type,
    severity,
    module,
    related_model="",
    related_object_id="",
    related_due_date=None,
    action_url="",
    roles=(ROLE_ADMIN, ROLE_SANITATION),
    check_idempotency=False,
    exclude_user=None,
    recipients=None,
):
    """
    Creates one Notification per currently-active user matching the specified roles (or, when given, in
    `recipients`, a User queryset), except `exclude_user` (the person who did the thing: nobody is told
    about what they did themselves).
    If check_idempotency is True, skips creation for any user where a Notification
    already exists with the exact same (recipient_user, notification_type, related_object_id, related_due_date).
    A fixed number of queries whatever the number of recipients: the recipients, the existing notices
    (idempotency only), their roles, and one bulk insert.
    """
    if recipients is None:
        recipients = User.objects.filter(profile__role__in=roles)
    recipient_ids = set(recipients.filter(is_active=True).values_list("pk", flat=True))
    exclude_pk = getattr(exclude_user, "pk", None)
    if exclude_pk is not None:
        recipient_ids.discard(exclude_pk)

    if check_idempotency and recipient_ids:
        existing = Notification.objects.filter(
            recipient_user_id__in=recipient_ids,
            notification_type=notification_type,
            related_object_id=str(related_object_id),
        )
        if related_due_date is not None:
            existing = existing.filter(related_due_date=related_due_date)
        recipient_ids -= set(existing.values_list("recipient_user_id", flat=True))

    if not recipient_ids:
        return []

    role_by_user = dict(UserProfile.objects.filter(user_id__in=recipient_ids).values_list("user_id", "role"))
    return Notification.objects.bulk_create([
        Notification(
            title=title,
            message=message,
            notification_type=notification_type,
            severity=severity,
            module=module,
            audience_type=NOTIFICATION_AUDIENCE_USER,
            recipient_user_id=user_id,
            target_role=role_by_user.get(user_id, ""),
            related_model=related_model,
            related_object_id=str(related_object_id),
            related_due_date=related_due_date,
            action_url=action_url,
        )
        for user_id in sorted(recipient_ids)
    ])


def notify_violation(establishment, inspection=None, actor=None):
    """The critical "Sanitary Violation" notice: Sanitation management (admin, head, Office) only, never
    the person who recorded the inspection. The message names the establishment and the inspection, never
    its findings (those stay on the record, where they are read)."""
    return notify_event("inspection_violation", establishment, actor=actor, inspection=inspection)


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# The Tourism module's two pieces of news. They are made by the code that SAVES a record or a review from the phone or by staff on the web: a call
# written in that view, never a post_save signal. That is how the Excel import is kept out of it: it saves with bulk_create, which sends no signal, and
# it does not call these, so importing thousands of rows makes no notice (the one who imports is looking at the result).
#
# What a notice SAYS is the survey ID and the name of the resort, never a person: the title and the message are read in a list that any of the
# staff sees, and that is no place for a visitor's name, email or number. The place to read the person is the record itself, which the notice opens.
# ---------------------------------------------------------------------------------------------------------------------------------------------------


def notify_new_tourist_record(record, actor=None):
    """One notice, for each admin and each Tourism Office user, that a visit was registered (from the phone, or added by staff on the web).
    `actor` is the staff user who added it on the web: THEY are not told about their own work, the others are. From the phone there is no actor, so
    everyone is told."""
    resort = record.resort.resort_name if record.resort_id else "a destination"
    when = f" on {record.arrival_date:%d %b %Y}" if getattr(record, "arrival_date", None) else ""
    return notify_staff_users(
        title="New tourist registration",
        message=f"A visit to {resort}{when} was registered (survey {record.survey_id}).",
        notification_type=NOTIFICATION_TYPE_NEW_REGISTRATION,
        severity=NOTIFICATION_SEVERITY_INFO,
        module=NOTIFICATION_MODULE_TOURISM,
        related_model="TouristRecord",
        related_object_id=str(record.survey_id),
        action_url=f"/tourist-data?openSurveyId={quote(str(record.survey_id), safe='')}",
        roles=TOURISM_NOTICE_ROLES,
        exclude_user=actor,
    )


def notify_new_feedback(entry):
    """One notice, for each admin and each Tourism Office user, that a review was sent from the phone."""
    resort = entry.destination.resort_name if entry.destination_id else "a destination"
    return notify_staff_users(
        title="New review",
        message=f"A {entry.rating}-star review was sent for {resort}.",
        notification_type=NOTIFICATION_TYPE_NEW_FEEDBACK,
        severity=NOTIFICATION_SEVERITY_INFO,
        module=NOTIFICATION_MODULE_TOURISM,
        related_model="FeedbackEntry",
        related_object_id=str(entry.pk),
        action_url=f"/feedback?openFeedbackId={entry.pk}",
        roles=TOURISM_NOTICE_ROLES,
    )


def notify_safely(make_notices, subject, **extra):
    """Runs one of the two above for something that has ALREADY been saved. A notice that cannot be made never undoes or fails what was being saved
    (a registration or a review is worth more than its notice): the failure is logged, in a savepoint so a database error does not break the request's
    own transaction, and the caller carries on."""
    try:
        with transaction.atomic():
            return make_notices(subject, **extra)
    except Exception:  # noqa: BLE001 - a notice must never fail the save it follows
        logger.exception("Could not make the notice for %r", subject)
        return []


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Sanitation staff notifications (N1, owner-approved plan, option A in-app). ONE policy table below says, for each event, who is told and what
# the notice says. The views and services call notify_event_safely() next to their log_activity(): a notice that cannot be made never fails the
# save. No migration: the events reuse notification_type "system" and are told apart by related_model / related_object_id and the title.
#
# Who: "Sanitation management" = admin (role admin or superuser), the Sanitation head and Office accounts (staff_access admin/head/manager).
# Community reports also go to every field account and new establishments to Establishment Inspectors; staff-account events go to admin +
# head only. Unclassified accounts, Tourism and inactive accounts are never told; neither is the actor. What: IDs, category, barangay, priority, a business name or an account label; NEVER a reporter's name, contact, description or photos,
# a household head's name, inspection findings or an archive reason.
# ---------------------------------------------------------------------------------------------------------------------------------------------------

RESULT_LABELS = {**dict(SANITARY_STATUS_CHOICES), "violation": "Non-Compliant"}
ENFORCEMENT_LABELS = dict(ENFORCEMENT_STAGE_CHOICES)
ACCOUNT_TYPE_NAMES = dict(SANITATION_ACCOUNT_TYPE_CHOICES)
HOUSEHOLD_DIGEST_MODEL = "HouseholdSurveyDay"


def sanitation_management():
    """Active admin (role admin or superuser), Sanitation head and Office accounts."""
    return User.objects.filter(is_active=True).filter(
        Q(is_superuser=True)
        | Q(profile__role=ROLE_ADMIN)
        | Q(profile__role=ROLE_SANITATION, profile__sanitation_account_type=SANITATION_ACCOUNT_OFFICE)
    )


def sanitation_management_and_field():
    """Management plus every active field account (Barangay Sanidad, Establishment Inspector,
    Household Surveyor). Never an unclassified sanitation account."""
    return User.objects.filter(is_active=True).filter(
        Q(pk__in=sanitation_management().values("pk"))
        | Q(profile__role=ROLE_SANITATION, profile__sanitation_account_type__in=SANITATION_FIELD_ACCOUNT_TYPES)
    )


def sanitation_management_and_establishment_inspectors():
    """Management plus every active Establishment Inspector."""
    return User.objects.filter(is_active=True).filter(
        Q(pk__in=sanitation_management().values("pk"))
        | Q(profile__role=ROLE_SANITATION, profile__sanitation_account_type=SANITATION_ACCOUNT_ESTABLISHMENT_INSPECTOR)
    )


def sanitation_account_admins():
    """Active admin (role admin or superuser) and Sanitation heads (office type AND the head group)."""
    heads = User.objects.filter(groups__name=HEAD_GROUP_NAME).values("pk")
    return User.objects.filter(is_active=True).filter(
        Q(is_superuser=True)
        | Q(profile__role=ROLE_ADMIN)
        | Q(profile__role=ROLE_SANITATION, profile__sanitation_account_type=SANITATION_ACCOUNT_OFFICE, pk__in=heads)
    )


def _establishment_url(establishment_id):
    return f"/sanitation/establishments?establishment={establishment_id}"


def _account_label(user):
    return shorten_label(f"{user.get_full_name() or user.username} ({user.username})", 120)


def _community_report(complaint):
    return dict(
        title="New community report",
        message=(f"Community report {complaint.complaint_id}: {shorten_label(complaint.category, 120)} in "
                 f"{complaint.barangay} (priority: {complaint.get_priority_display()})."),
        severity=NOTIFICATION_SEVERITY_WARNING if complaint.priority == COMPLAINT_PRIORITY_HIGH else NOTIFICATION_SEVERITY_INFO,
        related_model="SanitaryComplaint", related_object_id=complaint.pk, action_url="/sanitation/complaints",
    )


def _establishment_created(establishment):
    return dict(
        title="New establishment",
        message=f"{establishment.business_name} in {establishment.barangay} was registered (establishment {establishment.pk}).",
        related_model="SanitaryEstablishment", related_object_id=establishment.pk,
        action_url=_establishment_url(establishment.pk),
    )


def _establishment_archived(establishment):
    return dict(
        title="Establishment archived",
        message=f"{establishment.business_name} (establishment {establishment.pk}) was archived. Nothing was deleted.",
        related_model="SanitaryEstablishment", related_object_id=establishment.pk,
        action_url=_establishment_url(establishment.pk),
    )


def _establishment_restored(establishment):
    return dict(
        title="Establishment restored",
        message=f"{establishment.business_name} (establishment {establishment.pk}) was restored and is active again.",
        related_model="SanitaryEstablishment", related_object_id=establishment.pk,
        action_url=_establishment_url(establishment.pk),
    )


def _inspection_finalized(inspection):
    establishment = inspection.establishment
    result = RESULT_LABELS.get(inspection.status_after_inspection, inspection.status_after_inspection)
    return dict(
        title="Inspection finalized",
        message=(f"{establishment.business_name}: inspection {inspection.pk} dated "
                 f"{inspection.inspection_date:%d %b %Y} was finalized. Result: {result}."),
        related_model="SanitaryInspection", related_object_id=inspection.pk,
        action_url=_establishment_url(establishment.pk),
    )


def _inspection_violation(establishment, inspection=None):
    if inspection is not None:
        date = getattr(inspection, "inspection_date", None)
        dated = f" dated {date}" if date else ""
        message = (f"A sanitary violation was recorded for {establishment.business_name} "
                   f"during inspection (ID: {inspection.id}{dated}).")
    else:
        message = f"A sanitary violation was recorded for {establishment.business_name}."
    return dict(
        title=f"Sanitary Violation: {establishment.business_name}",
        message=message,
        notification_type=NOTIFICATION_TYPE_VIOLATION_ALERT,
        severity=NOTIFICATION_SEVERITY_CRITICAL,
        related_model="SanitaryEstablishment", related_object_id=establishment.id,
        action_url=f"/sanitation/establishments/{establishment.id}",
    )


def _permit_released(renewal):
    establishment = renewal.establishment
    permit = renewal.permit_number or establishment.permit_number or "-"
    return dict(
        title="Permit released",
        message=(f"Sanitary permit {permit} for {establishment.business_name} was released "
                 f"(renewal {renewal.renewal_id})."),
        related_model="SanitaryPermitRenewal", related_object_id=renewal.pk, action_url="/sanitation/renewals",
    )


def _enforcement_stage(establishment, stage=""):
    return dict(
        title="Enforcement stage issued",
        message=f"{establishment.business_name}: {ENFORCEMENT_LABELS.get(stage, stage)} was issued.",
        severity=NOTIFICATION_SEVERITY_CRITICAL if stage == "suspension" else NOTIFICATION_SEVERITY_WARNING,
        related_model="SanitaryEnforcementStage", related_object_id=establishment.pk,
        action_url=_establishment_url(establishment.pk),
    )


def _enforcement_complied(establishment, stage=""):
    return dict(
        title="Enforcement case closed",
        message=(f"{establishment.business_name} was marked as complied. "
                 f"The {ENFORCEMENT_LABELS.get(stage, stage)} stage was closed."),
        related_model="SanitaryEnforcementStage", related_object_id=establishment.pk,
        action_url=_establishment_url(establishment.pk),
    )


def _suspension_lifted(establishment):
    return dict(
        title="Suspension lifted",
        message=(f"{establishment.business_name}: the Suspension was lifted. "
                 f"Permit status: {establishment.get_permit_status_display()}."),
        related_model="SanitaryEnforcementStage", related_object_id=establishment.pk,
        action_url=_establishment_url(establishment.pk),
    )


def _staff(title, text):
    def build(user, **_details):
        return dict(title=title, message=text(user), related_model="StaffAccount", related_object_id=user.pk,
                    action_url="/sanitation/staff")
    return build


def _account_type_name(user):
    kind = getattr(getattr(user, "profile", None), "sanitation_account_type", "")
    return ACCOUNT_TYPE_NAMES.get(kind, "an unclassified account")


def _head_changed(user, made=True):
    words = "was made a sanitation head" if made else "is no longer a sanitation head"
    return dict(title="Sanitation head changed", message=f"{_account_label(user)} {words}.",
                related_model="StaffAccount", related_object_id=user.pk, action_url="/sanitation/staff")


def _account_display_name(user):
    return user.get_full_name() or user.username


def assigned_inspector_recipients(complaint, inspector_id=None, **_details):
    """The one account behind a report's assigned inspector (a display name from the inspector
    picker: active sanitation or admin accounts). The picker's id, when sent, must name an account
    with that exact name; without it the name must belong to exactly one such account. Otherwise
    nobody (no guessing between two people with the same name)."""
    name = (complaint.assigned_inspector or "").strip()
    if not name:
        return User.objects.none()
    candidates = User.objects.filter(is_active=True, profile__role__in=(ROLE_SANITATION, ROLE_ADMIN))
    if inspector_id not in (None, ""):
        try:
            chosen = candidates.filter(pk=int(inspector_id)).first()
        except (TypeError, ValueError):
            chosen = None
        if chosen is None or _account_display_name(chosen) != name:
            return User.objects.none()
        return User.objects.filter(pk=chosen.pk)
    matches = [user.pk for user in candidates if _account_display_name(user) == name]
    return User.objects.filter(pk=matches[0]) if len(matches) == 1 else User.objects.none()


# Recipients that depend on the event (the assigned inspector of THIS report).
assigned_inspector_recipients.per_event = True


def _schedule_label(complaint):
    date = complaint.inspection_scheduled_date
    if not date:
        return "no date set"
    text = f"{date.day} {date:%b %Y}"
    time = complaint.inspection_scheduled_time
    if time:
        text += f", {time.hour % 12 or 12}:{time:%M} {'AM' if time.hour < 12 else 'PM'}"
    return text


def _inspection_assigned(complaint, **_details):
    target = (complaint.establishment.business_name if complaint.establishment_id
              else f"{complaint.complaint_id} {shorten_label(complaint.category, 80)} ({complaint.barangay})")
    return dict(
        title="Inspection assigned",
        message=f"You have been assigned: {target} — {_schedule_label(complaint)}",
        related_model="SanitaryComplaint", related_object_id=complaint.pk, action_url="/sanitation/complaints",
    )


MANAGEMENT = sanitation_management
ACCOUNT_ADMINS = sanitation_account_admins
# Owner decision before the defense: field accounts are told about new community reports (all field
# types) and new establishments (Establishment Inspectors). Every other event stays management only.
MANAGEMENT_AND_FIELD = sanitation_management_and_field
MANAGEMENT_AND_INSPECTORS = sanitation_management_and_establishment_inspectors

# event: (who is told, what the notice says). "household_created" is grouped (see notify_household_created).
EVENT_POLICY = {
    "community_report_submitted": (MANAGEMENT_AND_FIELD, _community_report),
    "household_created": (MANAGEMENT, None),
    "establishment_created": (MANAGEMENT_AND_INSPECTORS, _establishment_created),
    "establishment_archived": (MANAGEMENT, _establishment_archived),
    "establishment_restored": (MANAGEMENT, _establishment_restored),
    "inspection_finalized": (MANAGEMENT, _inspection_finalized),
    "inspection_violation": (MANAGEMENT, _inspection_violation),
    "permit_released": (MANAGEMENT, _permit_released),
    # Only the assigned inspector (never the actor), when a report is scheduled with an inspector or
    # its inspector changes.
    "inspection_assigned": (assigned_inspector_recipients, _inspection_assigned),
    "enforcement_stage_changed": (MANAGEMENT, _enforcement_stage),
    "enforcement_stage_complied": (MANAGEMENT, _enforcement_complied),
    "suspension_lifted": (MANAGEMENT, _suspension_lifted),
    "staff_account_created": (ACCOUNT_ADMINS, _staff(
        "Staff account created", lambda user: f"{_account_label(user)} was created as {_account_type_name(user)}.")),
    "staff_account_type_changed": (ACCOUNT_ADMINS, _staff(
        "Staff account type changed", lambda user: f"{_account_label(user)} is now {_account_type_name(user)}.")),
    "staff_head_changed": (ACCOUNT_ADMINS, _head_changed),
    "staff_account_deactivated": (ACCOUNT_ADMINS, _staff(
        "Staff account deactivated", lambda user: f"{_account_label(user)} was deactivated.")),
    "staff_password_reset": (ACCOUNT_ADMINS, _staff(
        "Staff password reset",
        lambda user: f"The password of {_account_label(user)} was reset. They must sign in again on every device.")),
}


def notify_event(event, instance, actor=None, **details):
    """Tell the people EVENT_POLICY names about `instance` (already saved), never `actor`."""
    who, build = EVENT_POLICY[event]
    if event == "household_created":
        return notify_household_created(instance, actor=actor)
    notice = build(instance, **details)
    recipients = who(instance, **details) if getattr(who, "per_event", False) else who()
    return notify_staff_users(
        title=notice["title"],
        message=notice["message"],
        notification_type=notice.get("notification_type", NOTIFICATION_TYPE_SYSTEM),
        severity=notice.get("severity", NOTIFICATION_SEVERITY_INFO),
        module=NOTIFICATION_MODULE_SANITATION,
        related_model=notice["related_model"],
        related_object_id=str(notice["related_object_id"]),
        action_url=notice["action_url"],
        recipients=recipients,
        exclude_user=actor,
    )


def notify_event_safely(event, instance, actor=None, **details):
    """notify_event() through notify_safely(): a notice that cannot be made never fails the save."""
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    return notify_safely(lambda subject: notify_event(event, subject, actor=actor, **details), instance)


def _lock_household_digest(key, day):
    """Serializes the digest of one barangay and day across requests (PostgreSQL), so two households
    saved at the same time end in ONE notice per recipient. Held to the end of the transaction. SQLite
    serializes every writer already."""
    if connection.vendor != "postgresql":
        return
    digest = hashlib.sha256(f"household-digest|{key}|{day.isoformat()}".encode("utf-8")).digest()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [int.from_bytes(digest[:8], "big", signed=True)])


def notify_household_created(record, actor=None):
    """Grouped: ONE unread notice per recipient, per barangay, per day (Asia/Manila), updated in place:
    "N households surveyed in <barangay> today." N counts the households created in that barangay today.
    Once a recipient has read theirs, the next household starts a new unread one. Never the head's name."""
    day = timezone.localdate()
    barangay = record.barangay
    key = barangay[:60]
    start = timezone.make_aware(datetime.combine(day, time.min))
    with transaction.atomic():
        _lock_household_digest(key, day)
        count = HouseholdSanitationRecord.objects.filter(
            barangay=barangay, created_at__gte=start, created_at__lt=start + timedelta(days=1),
        ).count()
        message = f"{count} {'household' if count == 1 else 'households'} surveyed in {barangay} today."
        recipient_ids = set(sanitation_management().values_list("pk", flat=True))
        actor_pk = getattr(actor, "pk", None)
        recipient_ids.discard(actor_pk)
        unread = Notification.objects.filter(
            recipient_user_id__in=recipient_ids, notification_type=NOTIFICATION_TYPE_SYSTEM,
            module=NOTIFICATION_MODULE_SANITATION, related_model=HOUSEHOLD_DIGEST_MODEL,
            related_object_id=key, related_due_date=day, is_read=False,
        )
        updated = set(unread.values_list("recipient_user_id", flat=True))
        if updated:
            unread.update(message=message, created_at=timezone.now())
        missing = recipient_ids - updated
        if not missing:
            return []
        return notify_staff_users(
            title="Households surveyed",
            message=message,
            notification_type=NOTIFICATION_TYPE_SYSTEM,
            severity=NOTIFICATION_SEVERITY_INFO,
            module=NOTIFICATION_MODULE_SANITATION,
            related_model=HOUSEHOLD_DIGEST_MODEL,
            related_object_id=key,
            related_due_date=day,
            action_url="/sanitation/households",
            recipients=User.objects.filter(pk__in=missing),
        )


READ_RETENTION = timedelta(days=90)
ALL_RETENTION = timedelta(days=180)


def purge_old_notifications(now=None, batch_size=500, max_batches=20):
    """Deletes staff notices (one row per recipient) that are READ and older than 90 days, and ALL older
    than 180 days, in bounded batches (at most batch_size * max_batches rows per call; the daily cron
    finishes the rest on later days). Public advisories are never touched. Returns the number deleted."""
    now = now or timezone.now()
    expired = Notification.objects.filter(
        audience_type=NOTIFICATION_AUDIENCE_USER, recipient_user__isnull=False,
    ).filter(Q(is_read=True, created_at__lt=now - READ_RETENTION) | Q(created_at__lt=now - ALL_RETENTION))
    deleted = 0
    for _ in range(max_batches):
        ids = list(expired.order_by("pk").values_list("pk", flat=True)[:batch_size])
        if not ids:
            break
        deleted += Notification.objects.filter(pk__in=ids).delete()[0]
    return deleted
