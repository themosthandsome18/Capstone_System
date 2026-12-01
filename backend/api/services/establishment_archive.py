"""Archive instead of delete for Sanitation establishments (owner decision 2026-11-30).

An archived establishment keeps every row (inspections, renewals, photos, tracking code,
logs) and stays viewable, but it is read-only: edits, new inspections, finalizing a draft,
renewal actions, tracking-code issue/reset, enforcement stages and Tourism linking answer
409 establishment_archived and write nothing. Restore (unarchive) makes it active again;
frozen drafts and renewals continue from where they were. Current lists and counts leave
archived establishments out (`active_establishments`).

Only admin, the Sanitation head and Office accounts may archive or restore (the same
`staff_access` levels that manage staff accounts); field and unclassified accounts get 403.
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException

from api.models import ACTION_UPDATE, MODULE_SANITATION, SanitaryEstablishment
from api.services.activity import log_activity
from api.services.staff_accounts import ACCESS_ADMIN, ACCESS_HEAD, ACCESS_MANAGER, staff_access

ESTABLISHMENT_ARCHIVED_CODE = "establishment_archived"
ESTABLISHMENT_ARCHIVED_MESSAGE = (
    "This establishment is archived, so it cannot be changed. Its records stay viewable. "
    "Restore it first to make changes."
)
ARCHIVE_REASON_MAX_LENGTH = 500
ARCHIVE_ACCESS = {ACCESS_ADMIN, ACCESS_HEAD, ACCESS_MANAGER}
PORTAL_CLOSED_MESSAGE = "This establishment record is closed. Please contact the Sanitation Section."
PERMIT_VERIFY_CLOSED_MESSAGE = "Not valid: establishment record closed"


class EstablishmentArchived(APIException):
    status_code = 409
    default_code = ESTABLISHMENT_ARCHIVED_CODE

    def __init__(self):
        super().__init__({"code": ESTABLISHMENT_ARCHIVED_CODE, "detail": ESTABLISHMENT_ARCHIVED_MESSAGE})


def archived_response_body():
    return {"code": ESTABLISHMENT_ARCHIVED_CODE, "detail": ESTABLISHMENT_ARCHIVED_MESSAGE}


def ensure_not_archived(establishment):
    """Raise 409 establishment_archived. Call it on a row locked in the current transaction."""
    if establishment is not None and establishment.is_archived:
        raise EstablishmentArchived()


def active_establishments(queryset=None):
    """Establishments for current lists and counts (archived ones left out)."""
    if queryset is None:
        queryset = SanitaryEstablishment.objects.all()
    return queryset.filter(is_archived=False)


def can_archive(user):
    return staff_access(user) in ARCHIVE_ACCESS


def clean_reason(value):
    """The optional reason: text, trimmed, at most ARCHIVE_REASON_MAX_LENGTH characters. None means invalid."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if len(value) <= ARCHIVE_REASON_MAX_LENGTH else None


def set_archived(request, establishment_id, archived, reason=""):
    """Archive or restore one establishment, with its row locked. Idempotent: doing it twice
    changes nothing and logs nothing. Writes the archive columns only (no updated_at)."""
    with transaction.atomic():
        establishment = get_object_or_404(
            SanitaryEstablishment.objects.select_for_update(), pk=establishment_id,
        )
        if establishment.is_archived == archived:
            return establishment, False
        establishment.is_archived = archived
        establishment.archived_at = timezone.now() if archived else None
        establishment.archived_by = request.user if archived else None
        establishment.archive_reason = reason if archived else ""
        SanitaryEstablishment.objects.filter(pk=establishment.pk).update(
            is_archived=establishment.is_archived,
            archived_at=establishment.archived_at,
            archived_by=establishment.archived_by,
            archive_reason=establishment.archive_reason,
        )
        label = f"Establishment {'archived' if archived else 'restored'}: {establishment.business_name}"
        if archived and reason:
            label = f"{label} (reason: {reason})"
        log_activity(request, MODULE_SANITATION, ACTION_UPDATE, establishment,
                     label=label[:255], record_id=establishment.pk)
        from api.services.notifications import notify_event_safely
        notify_event_safely("establishment_archived" if archived else "establishment_restored",
                            establishment, request.user)
    return establishment, True
