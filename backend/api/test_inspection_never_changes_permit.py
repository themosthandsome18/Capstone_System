"""SAN-28 B4d: an inspection never changes the permit."""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone as dt_timezone
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from api.models import (
    SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection, SanitaryPermitRenewal,
    SanitaryRequirement, UserProfile,
)
from api.services import sanitation

WEB = "/api/sanitation/inspections/"
MOBILE = "/api/mobile/sanitation/inspections/"
DRAFT = "draft finalization"
PATHS = (WEB, MOBILE, DRAFT)
NAMES = ("Alpha", "Bravo")
ALL, SOME, NOTHING = (True, True), (True, False), (False, False)
RESULT = {ALL: "good_standing", SOME: "for_completion", NOTHING: "violation"}
T0 = datetime(2026, 3, 1, tzinfo=dt_timezone.utc)


class Fixture:
    def setUp(self):
        super().setUp()
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic permit rule type")
        for name in NAMES:
            SanitaryRequirement.objects.create(
                business_type=self.kind, permit_size="sp", requirement_name=name)
        self.staff = User.objects.create_user("permit_rule_staff")
        UserProfile.objects.update_or_create(user=self.staff, defaults={"role": "sanitation"})
        self.client = self.api()

    def api(self):
        client = APIClient()
        client.force_authenticate(self.staff)
        return client

    def establishment(self, permit="active", has_permit=True, stage=""):
        record = SanitaryEstablishment.objects.create(
            business_name=f"Synthetic permit rule {SanitaryEstablishment.objects.count()}",
            owner_name="Synthetic Owner", business_type=self.kind, permit_size="sp",
            barangay="Daungan", address="Synthetic", compliance_status="not_yet_inspected",
            has_permit=has_permit, permit_status=permit, permit_expiry_date="2026-12-31")
        # Set directly, so a legacy inconsistent row can be built too.
        SanitaryEstablishment.objects.filter(pk=record.pk).update(
            enforcement_stage=stage, permit_status=permit, updated_at=T0)
        return record

    @staticmethod
    def stored(record):
        return SanitaryEstablishment.objects.values().get(pk=record.pk)

    @staticmethod
    def items(ticks):
        return [{"requirement_name": n, "is_complied": t} for n, t in zip(NAMES, ticks)]

    def draft(self, record, ticks):
        draft = SanitaryInspection.objects.create(
            establishment=record, inspector_name="Draft inspector", inspection_date="2026-03-10",
            is_draft=True)
        for name, tick in zip(NAMES, ticks):
            draft.checklist_items.create(requirement_name=name, is_complied=tick)
        return draft

    def inspect(self, record, ticks, path=WEB, day="2026-03-10"):
        if path == DRAFT:
            response = self.client.patch(
                f"{WEB}{self.draft(record, ticks).pk}/", {"is_draft": False}, format="json")
            self.assertEqual(response.status_code, 200, response.content)
        else:
            response = self.client.post(path, {
                "establishment": record.pk, "inspection_date": day, "is_draft": False,
                "checklist_items": self.items(ticks)}, format="json")
            self.assertEqual(response.status_code, 201, response.content)


@override_settings(USE_SEED_DATA=False)
class InspectionNeverChangesPermitTests(Fixture, TestCase):
    def check(self, ticks, permit, has_permit=True, stage=""):
        for path in PATHS:
            with self.subTest(path=path):
                record = self.establishment(permit, has_permit, stage)
                before = self.stored(record)
                self.inspect(record, ticks, path)
                after = self.stored(record)
                self.assertEqual(after["permit_status"], permit)
                self.assertEqual(after["compliance_status"], RESULT[ticks])
                self.assertGreater(after["updated_at"], T0)
                for key in before.keys() - {"compliance_status", "updated_at"}:
                    self.assertEqual(after[key], before[key], key)

    def test_manually_suspended_all_ticked_stays_suspended(self):
        self.check(ALL, "suspended")

    def test_manually_suspended_some_ticked_stays_suspended(self):
        self.check(SOME, "suspended")

    def test_no_permit_all_ticked_stays_no_permit(self):
        self.check(ALL, "no_permit", has_permit=False)

    def test_no_permit_some_ticked_stays_no_permit(self):
        self.check(SOME, "no_permit", has_permit=False)

    def test_active_some_ticked_stays_active(self):
        self.check(SOME, "active")

    def test_active_none_ticked_stays_active(self):
        self.check(NOTHING, "active")

    def test_active_all_ticked_stays_active(self):
        self.check(ALL, "active")

    def test_conditional_all_ticked_stays_conditional(self):
        self.check(ALL, "conditional")

    def test_renewal_due_all_ticked_stays_renewal_due(self):
        self.check(ALL, "renewal_due")

    def test_renewal_due_some_ticked_stays_renewal_due(self):
        self.check(SOME, "renewal_due")

    def test_enforcement_suspension_is_unchanged(self):
        for ticks in (ALL, SOME, NOTHING):
            with self.subTest(ticks=ticks):
                self.check(ticks, "suspended", stage="suspension")

    def test_every_earlier_enforcement_stage_keeps_the_permit(self):
        for stage in ("warning", "nov_1", "nov_2", "nov_3"):
            with self.subTest(stage=stage):
                self.check(ALL, "conditional", stage=stage)

    def test_repeated_inspections_only_move_compliance(self):
        record = self.establishment("renewal_due")
        for day, ticks in enumerate((ALL, SOME, NOTHING, ALL), start=10):
            self.inspect(record, ticks, day=f"2026-03-{day}")
            after = self.stored(record)
            self.assertEqual((after["compliance_status"], after["permit_status"]),
                             (RESULT[ticks], "renewal_due"))

    def test_drafts_change_nothing(self):
        record = self.establishment("suspended")
        before = self.stored(record)
        response = self.client.post(WEB, {
            "establishment": record.pk, "inspection_date": "2026-03-10", "is_draft": True,
            "checklist_items": self.items(ALL)}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.stored(record), before)

    def test_the_violation_notification_is_unchanged(self):
        record = self.establishment("suspended")
        with patch("api.services.notifications.notify_violation") as notify:
            self.inspect(record, NOTHING, day="2026-03-10")
            self.inspect(record, NOTHING, day="2026-03-11")
        notify.assert_called_once()
        self.assertEqual(self.stored(record)["permit_status"], "suspended")


@override_settings(USE_SEED_DATA=False)
class SyncWriteTests(Fixture, TestCase):
    def sync(self, record, status):
        inspection = SanitaryInspection.objects.create(
            establishment=record, inspector_name="Stored inspector", inspection_date="2026-03-10",
            status_after_inspection=status)
        with CaptureQueriesContext(connection) as queries:
            sanitation.sync_establishment_after_inspection(inspection)
        return [q["sql"] for q in queries.captured_queries
                if q["sql"].startswith('UPDATE "api_sanitaryestablishment"')]

    def test_the_sync_writes_compliance_and_updated_at_only(self):
        for status in ("good_standing", "upcoming", "for_completion", "violation", "no_permit"):
            with self.subTest(status=status):
                updates = self.sync(self.establishment("suspended"), status)
                self.assertEqual(len(updates), 1)
                columns = set(re.findall(r'"(\w+)" = ', updates[0].split(" WHERE ")[0]))
                self.assertEqual(columns, {"compliance_status", "updated_at"})

    def test_legacy_results_do_not_move_the_permit(self):
        for status in ("upcoming", "no_permit"):
            with self.subTest(status=status):
                record = self.establishment("active")
                self.sync(record, status)
                after = self.stored(record)
                self.assertEqual((after["compliance_status"], after["permit_status"]), (status, "active"))

    def test_a_suspension_is_never_lifted(self):
        record = self.establishment("suspended", stage="suspension")
        self.sync(record, "good_standing")
        after = self.stored(record)
        self.assertEqual((after["enforcement_stage"], after["permit_status"], after["compliance_status"]),
                         ("suspension", "suspended", "good_standing"))

    def test_the_sync_does_not_repair_an_inconsistent_suspension(self):
        # Only a raw write can create this row; the sync no longer writes the permit at all.
        record = self.establishment("active", stage="suspension")
        self.sync(record, "good_standing")
        self.assertEqual(self.stored(record)["permit_status"], "active")

    def test_save_still_forces_suspended_when_the_permit_is_written(self):
        for fields in (None, ["permit_status"]):
            with self.subTest(update_fields=fields):
                record = self.establishment("suspended", stage="suspension")
                record.refresh_from_db()
                record.permit_status = "active"
                record.save(update_fields=fields)
                self.assertEqual(self.stored(record)["permit_status"], "suspended")


@override_settings(USE_SEED_DATA=False)
class OtherPermitWritersTests(Fixture, TestCase):
    def renewal(self, record):
        return SanitaryPermitRenewal.objects.create(
            renewal_id=f"SYN-B4D-{record.pk}", establishment=record, permit_number="SYN-B4D",
            expiration_date=date(2026, 12, 31), stage="approved")

    def patch_renewal(self, renewal, action):
        response = self.client.patch(
            f"/api/sanitation/renewals/{renewal.pk}/", {"action": action}, format="json")
        self.assertEqual(response.status_code, 200, response.content)

    def test_renewal_release_still_activates(self):
        for permit, has_permit in (("conditional", True), ("renewal_due", True), ("no_permit", False),
                                   ("suspended", True)):
            with self.subTest(permit=permit):
                record = self.establishment(permit, has_permit)
                self.patch_renewal(self.renewal(record), "mark_released")
                after = self.stored(record)
                self.assertEqual((after["permit_status"], after["has_permit"]), ("active", True))

    def test_resolve_overdue_still_activates(self):
        record = self.establishment("renewal_due")
        self.patch_renewal(self.renewal(record), "resolve_overdue")
        self.assertEqual(self.stored(record)["permit_status"], "active")

    def test_a_renewal_cannot_lift_an_enforcement_suspension(self):
        record = self.establishment("suspended", stage="suspension")
        self.patch_renewal(self.renewal(record), "mark_released")
        self.assertEqual(self.stored(record)["permit_status"], "suspended")

    def test_enforcement_still_suspends_and_an_inspection_keeps_it(self):
        record = self.establishment("active", stage="nov_3")
        response = self.client.post(
            f"/api/sanitation/establishments/{record.pk}/enforcement-stage/",
            {"stage": "suspension", "expected_previous_stage": "nov_3"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.stored(record)["permit_status"], "suspended")
        self.inspect(record, ALL)
        self.assertEqual(self.stored(record)["permit_status"], "suspended")

    def test_a_staff_edit_still_changes_it_and_an_inspection_keeps_the_edit(self):
        record = self.establishment("active")
        response = self.client.patch(
            f"/api/sanitation/establishments/{record.pk}/", {"permit_status": "suspended"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.inspect(record, ALL)
        self.assertEqual(self.stored(record)["permit_status"], "suspended")

    def test_the_inspection_then_renewal_order_still_ends_active(self):
        record = self.establishment("conditional")
        self.inspect(record, ALL)
        self.assertEqual(self.stored(record)["permit_status"], "conditional")
        self.patch_renewal(self.renewal(record), "mark_released")
        self.assertEqual(self.stored(record)["permit_status"], "active")


@skipUnless(connection.vendor == "postgresql", "Requires an owned, disposable PostgreSQL")
@override_settings(USE_SEED_DATA=False)
class PermitRacePostgresTests(Fixture, TransactionTestCase):
    def finalize_in_thread(self, pk):
        try:
            return self.api().patch(f"{WEB}{pk}/", {"is_draft": False}, format="json").status_code
        finally:
            connections.close_all()

    def test_a_waiting_finalization_keeps_a_committed_suspension(self):
        record = self.establishment("active")
        draft = self.draft(record, ALL)
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                SanitaryEstablishment.objects.select_for_update().get(pk=record.pk)
                pending = pool.submit(self.finalize_in_thread, draft.pk)
                deadline = time.monotonic() + 15
                waiting = 0
                while time.monotonic() < deadline and not waiting:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_stat_clear_snapshot()")
                        cursor.execute(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                            "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'")
                        waiting = cursor.fetchone()[0]
                    time.sleep(0.05)
                self.assertEqual(waiting, 1)
                SanitaryEstablishment.objects.filter(pk=record.pk).update(permit_status="suspended")
            self.assertEqual(pending.result(timeout=30), 200)
        after = self.stored(record)
        self.assertEqual((after["compliance_status"], after["permit_status"]),
                         ("good_standing", "suspended"))
