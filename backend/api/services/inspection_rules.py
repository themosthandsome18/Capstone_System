"""Which inspection is current, and what a finalization must pass against it (SAN-28 B2, B5).

(A module of its own: serializers cannot import services.sanitation, which imports them.)
"""

from zoneinfo import ZoneInfo

from django.db import connection
from django.db.models import F
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import APIException

from ..models import SanitaryInspection, SanitaryRequirement
from .requirements import match_rows_to_catalogue
from .tracking_codes import portal_requirement_notes_from

MANILA = ZoneInfo("Asia/Manila")


def lock_requirement_catalogue():
    """Before establishment/inspection locks, until commit: freeze catalogue DML.

    PostgreSQL INSERT/UPDATE/DELETE (admin, ORM, seeder, or SQL) take ROW EXCLUSIVE,
    which conflicts with SHARE. Inspection transactions can share this lock.
    Unlike locking existing rows, this also prevents phantom additions. SQLite's
    transaction/database locking remains in charge there; PostgreSQL is the
    concurrency acceptance target. Never hold this lock during a photo upload.
    """
    if connection.vendor == "postgresql":
        if not connection.in_atomic_block:
            raise RuntimeError("Catalogue admission requires a transaction")
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE " + connection.ops.quote_name(SanitaryRequirement._meta.db_table)
                           + " IN SHARE MODE")


def catalogue_snapshot(establishment, catalogue):
    return {
        "version": 1, "business_type_id": establishment.business_type_id,
        "permit_size": establishment.permit_size,
        "requirements": [[row.pk, row.requirement_name, row.is_required]
                         for row in sorted(catalogue, key=lambda row: row.pk)],
    }


def require_unchanged_catalogue(expected, actual):
    if expected is not None and expected != actual:
        raise InspectionRuleError(409, "requirements_changed",
                                  "The requirement catalogue changed. Reload and review this draft; "
                                  "its saved evidence has been retained.")


def ensure_finalized_is_current(inspection):
    # Called inside the write transaction. An error rolls back the candidate too.
    if not inspection.is_draft and current_inspection(inspection.establishment).pk != inspection.pk:
        raise InspectionRuleError(400, "older_than_current",
                                  "This inspection sorts before the current inspection. "
                                  "Reload the current state before finalizing.")


def finalized_inspections_newest_first(inspections):
    """The one definition of "latest inspection": an establishment's first row is its current one."""
    return inspections.filter(is_draft=False).order_by(
        F("inspection_date").desc(),
        Coalesce("finalized_at", "created_at").desc(),
        F("id").desc(),
    )


def current_inspection(establishment):
    return finalized_inspections_newest_first(
        SanitaryInspection.objects.filter(establishment=establishment)
    ).first()


def may_pass_on_notes(source):
    """Whether `source`'s requirement notes may pre-fill a newer inspection. Only notes already
    allowed on the portal travel (PORTAL_REQUIREMENT_NOTES_FROM): older ones stay private, and an
    unset or invalid setting passes on nothing."""
    if source is None or source.finalized_at is None:
        return False
    notes_from = portal_requirement_notes_from()
    return notes_from is not None and source.finalized_at >= notes_from


def carry_requirement_notes(source, items):
    """On a new inspection only: give each checklist item without a note the note of the matching
    row of `source` (the current finalized inspection). Notes only; nothing else is copied."""
    if not may_pass_on_notes(source):
        return
    rows = source.checklist_items.order_by("id").values_list("requirement_name", "notes")
    matches = match_rows_to_catalogue([item["requirement_name"] for item in items], rows).matches
    for item, row in zip(items, matches):
        if row and row[1] and not item.get("notes"):
            item["notes"] = row[1]


def today_in_manila():
    return timezone.localdate(timezone=MANILA)


class InspectionRuleError(APIException):
    """A plain JSON body: `code`, `detail` and the given values, kept as they are.

    (APIException alone would turn numbers and null into strings.) Raising rolls the request back.
    """

    def __init__(self, status_code, code, detail, **values):
        self.status_code = status_code
        super().__init__(detail)
        self.detail = {"code": code, "detail": detail, **values}


def reject_future_date(inspection_date):
    today = today_in_manila()
    if inspection_date > today:
        raise InspectionRuleError(
            400, "future_inspection_date",
            f"The inspection date cannot be later than today ({today.isoformat()}).",
        )


def check_against_current(establishment, inspection_date, base_known, base_id):
    """Run under the establishment lock, before anything is written.

    `base_known`: the client sent the base it pre-filled from (or a draft stored one). A client
    that sends none keeps the earlier behaviour. A retry of a request that already succeeded
    fails here, because its inspection is now the current one.
    """
    current = current_inspection(establishment)
    current_id = current.pk if current else None
    if base_known and base_id != current_id:
        raise InspectionStateChanged(current)
    if current is not None and inspection_date < current.inspection_date:
        raise InspectionRuleError(
            400, "older_than_current",
            "This inspection is dated earlier than the establishment's current inspection "
            f"({current.inspection_date.isoformat()}). Only an inspection dated on or after "
            "that date can be finalized.",
        )


class InspectionStateChanged(InspectionRuleError):
    def __init__(self, current):
        super().__init__(
            409, "inspection_state_changed",
            "Another inspection of this establishment was finalized after this form was loaded. "
            "Reload the establishment's requirements and check this inspection again.",
            current_inspection_id=current.pk if current else None,
            current_inspection_date=current.inspection_date.isoformat() if current else None,
        )


def require_every_current_requirement(establishment, catalogue, rows):
    """For clients that send a base: a row for each of today's requirements, or reload."""
    if any(row is None for row in match_rows_to_catalogue(catalogue, rows).matches):
        raise InspectionRuleError(
            409, "requirements_changed",
            f"The requirements for {establishment.business_type.name} have changed since this "
            "form was loaded. Reload the requirements and check this inspection again.",
        )
