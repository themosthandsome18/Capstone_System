import json

from django.db import OperationalError, connection, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from api.models import (
    ACTION_UPDATE, MODULE_SANITATION, SANITARY_STATUS_GOOD, ActivityLog, SanitaryEstablishment,
)
from api.services.activity import LABEL_MAX
from api.services.establishment_archive import ensure_not_archived


class StaleEnforcementStage(APIException):
    status_code = 409
    default_detail = {
        "code": "stale_enforcement_stage",
        "detail": "The enforcement stage changed. Refresh before issuing another stage.",
    }


NEXT_STAGE = {"": "warning", "warning": "nov_1", "nov_1": "nov_2", "nov_2": "nov_3", "nov_3": "suspension"}


class ComplianceRefused(APIException):
    status_code = 400

    def __init__(self, code, detail):
        super().__init__({"code": code, "detail": detail})


def issue_enforcement_stage(establishment_id, actor, stage, expected_previous_stage):
    try:
        with transaction.atomic():
            establishment = get_object_or_404(
                SanitaryEstablishment.objects.select_for_update(), pk=establishment_id,
            )
            ensure_not_archived(establishment)
            previous = establishment.enforcement_stage
            if previous != expected_previous_stage:
                raise StaleEnforcementStage()
            if previous == stage:
                return establishment, None
            if NEXT_STAGE.get(previous) != stage:
                raise ValidationError({"stage": "Only the next manual enforcement stage may be issued."})

            # Conditional update is a second database-level guard. PostgreSQL
            # serializes issuers on the row lock; SQLite may instead reject a
            # competing writer with SQLITE_BUSY, handled after atomic rollback.
            changed_at = timezone.now()
            updates = {"enforcement_stage": stage, "updated_at": changed_at}
            if stage == "suspension":
                updates["permit_status"] = "suspended"
            changed = SanitaryEstablishment.objects.filter(
                pk=establishment.pk, enforcement_stage=previous,
            ).update(**updates)
            if changed != 1:
                raise StaleEnforcementStage()
            event = ActivityLog.objects.create(
                user=actor, module=MODULE_SANITATION, action=ACTION_UPDATE,
                record_type="SanitaryEnforcementStage", record_id=str(establishment.pk),
                record_label=json.dumps({
                    "previous_stage": previous, "new_stage": stage, "actor_id": actor.pk,
                }, separators=(",", ":")),
            )
            establishment.enforcement_stage = stage
            if stage == "suspension":
                establishment.permit_status = "suspended"
            establishment.updated_at = changed_at
            from api.services.notifications import notify_event_safely
            notify_event_safely("enforcement_stage_changed", establishment, actor, stage=stage)
            return establishment, event
    except OperationalError as exc:
        if connection.vendor == "sqlite" and "locked" in str(exc).lower():
            raise StaleEnforcementStage() from exc
        raise


def mark_enforcement_complied(establishment_id, actor, expected_previous_stage, note):
    """Close an open case (Warning to NOV 3): the stage returns to blank, so the next one
    issued is Warning again. The permit status is not touched; suspension is final."""
    try:
        with transaction.atomic():
            establishment = get_object_or_404(
                SanitaryEstablishment.objects.select_for_update(), pk=establishment_id,
            )
            ensure_not_archived(establishment)
            previous = establishment.enforcement_stage
            if previous != expected_previous_stage:
                raise StaleEnforcementStage()
            if previous == "suspension":
                raise ComplianceRefused("suspension_final", "Suspension is final.")
            if not previous:
                raise ComplianceRefused("no_enforcement_stage", "No enforcement stage is recorded.")
            # The stored value Permit Monitoring shows in its Compliance column.
            if establishment.compliance_status != SANITARY_STATUS_GOOD:
                raise ComplianceRefused("not_good_standing", "Needs a passing re-inspection first.")

            # The note lives in the log label (a 255-character column), so refuse rather than cut it.
            label = json.dumps({
                "previous_stage": previous, "new_stage": "complied", "actor_id": actor.pk, "note": note,
            }, separators=(",", ":"), ensure_ascii=False)
            if len(label) > LABEL_MAX:
                raise ValidationError({"note": "This note is too long to record. Please shorten it."})

            changed_at = timezone.now()
            changed = SanitaryEstablishment.objects.filter(
                pk=establishment.pk, enforcement_stage=previous,
                compliance_status=SANITARY_STATUS_GOOD,
            ).update(enforcement_stage="", updated_at=changed_at)
            if changed != 1:
                raise StaleEnforcementStage()
            event = ActivityLog.objects.create(
                user=actor, module=MODULE_SANITATION, action=ACTION_UPDATE,
                record_type="SanitaryEnforcementStage", record_id=str(establishment.pk),
                record_label=label,
            )
            establishment.enforcement_stage = ""
            establishment.updated_at = changed_at
            from api.services.notifications import notify_event_safely
            notify_event_safely("enforcement_stage_complied", establishment, actor, stage=previous)
            return establishment, event
    except OperationalError as exc:
        if connection.vendor == "sqlite" and "locked" in str(exc).lower():
            raise StaleEnforcementStage() from exc
        raise
