"""SAN-28 B2: finalized_at, the one current-inspection selector and the locked, narrow sync.

Admin tests need django.contrib.admin. Concurrency tests need an owned, disposable PostgreSQL.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest import skipUnless
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.query import QuerySet
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from api.models import (
    Notification, Resort, SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryRequirement, UserProfile,
)
from api.services import sanitation
from api.services.tracking_codes import issue_tracking_code

WEB = "/api/sanitation/inspections/"
MOBILE = "/api/mobile/sanitation/inspections/"
ENC_KEY = Fernet.generate_key().decode()  # Generated at test time; never a real key.
T0 = datetime(2026, 3, 10, 2, 0, tzinfo=dt_timezone.utc)
MISSING = object()


def detail(pk):
    return f"{WEB}{pk}/"


class Fixture:
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(
            name="Synthetic current type", inspection_frequency="monthly")
        SanitaryRequirement.objects.create(
            business_type=self.kind, permit_size="sp", requirement_name="Requirement A")
        self.record = self.establishment("Alpha")
        self.other = self.establishment("Bravo")
        self.user = User.objects.create_user("synthetic_current_staff")
        UserProfile.objects.update_or_create(user=self.user, defaults={"role": "sanitation"})
        self.client = self.api()

    def api(self):
        client = APIClient()
        client.force_authenticate(self.user)
        return client

    def establishment(self, name):
        return SanitaryEstablishment.objects.create(
            business_name="Synthetic " + name, owner_name="Synthetic Owner", business_type=self.kind,
            permit_size="sp", barangay="Daungan", address="Original address", remarks="Original",
            compliance_status="good_standing", permit_status="active")

    def saved(self, day="2026-03-10", status="good_standing", draft=False, record=None, **values):
        inspection = SanitaryInspection.objects.create(
            establishment=record or self.record, inspector_name="Stored inspector",
            inspection_date=day, status_after_inspection=status, is_draft=draft, **values)
        inspection.checklist_items.create(
            requirement_name="Requirement A", is_complied=status != "violation")
        return inspection

    def second_requirement(self):
        """With it, one tick is For Completion."""
        SanitaryRequirement.objects.create(
            business_type=self.kind, permit_size="sp", requirement_name="Requirement B")

    def stamp(self, inspection, finalized, created):
        self.assertIn("finalized_at", [field.name for field in SanitaryInspection._meta.fields])
        SanitaryInspection.objects.filter(pk=inspection.pk).update(
            finalized_at=finalized, created_at=created)

    def body(self, day="2026-03-10", status="violation", **changes):
        return {
            "establishment": self.record.pk, "inspection_date": day,
            "status_after_inspection": status, "is_draft": False,
            "checklist_items": [{"requirement_name": "Requirement A", "is_complied": status != "violation"}],
            **changes,
        }

    def create(self, url=WEB, **changes):
        response = self.client.post(url, self.body(**changes), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    def finalize(self, pk, status="violation"):
        response = self.client.patch(
            detail(pk), {"is_draft": False, "status_after_inspection": status}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response

    def stored(self, record=None):
        return SanitaryEstablishment.objects.values().get(pk=(record or self.record).pk)

    def finalized_at(self, pk):
        return SanitaryInspection.objects.values().get(pk=pk).get("finalized_at", MISSING)

    def current(self, record=None):
        selector = getattr(sanitation, "current_inspection", None)
        self.assertIsNotNone(selector, "current_inspection is missing")
        found = selector(record or self.record)
        return found.pk if found else None

    def make_resort(self):
        return Resort.objects.create(
            resort_id=831, resort_name="Synthetic Resort", type="Beach Resort", location="Synthetic",
            short_description="Synthetic", access="Land", latitude=14.19, longitude=121.73,
            with_mayors_permit=True)


@override_settings(USE_SEED_DATA=False)
class FinalizedAtTests(Fixture, TestCase):
    def test_finalized_create_sets_server_time_web_and_mobile(self):
        for url in (WEB, MOBILE):
            with self.subTest(url=url), patch("django.utils.timezone.now", return_value=T0):
                self.assertEqual(self.finalized_at(self.create(url)), T0)

    def test_drafts_have_no_finalized_at(self):
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                self.assertIsNone(self.finalized_at(self.create(url, is_draft=True)))

    def test_editing_a_draft_does_not_set_it(self):
        pk = self.create(is_draft=True)
        response = self.client.patch(detail(pk), {"remarks": "Draft edit"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(self.finalized_at(pk))

    def test_put_and_patch_finalization_set_server_time(self):
        for method in ("put", "patch"):
            pk = self.create(is_draft=True)
            row = SanitaryInspection.objects.get(pk=pk).checklist_items.get()
            body = self.body(checklist_items=[
                {"id": row.pk, "requirement_name": "Requirement A", "is_complied": True}])
            with self.subTest(method=method), patch("django.utils.timezone.now", return_value=T0):
                response = getattr(self.client, method)(detail(pk), body, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(self.finalized_at(pk), T0)

    def test_a_failed_finalization_does_not_set_it(self):
        pk = self.create(is_draft=True, checklist_items=[])
        response = self.client.patch(detail(pk), {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self.finalized_at(pk))

    def test_client_cannot_choose_it(self):
        with patch("django.utils.timezone.now", return_value=T0):
            pk = self.create(finalized_at="2001-01-01T00:00:00Z")
        self.assertEqual(self.finalized_at(pk), T0)

    def test_it_never_changes_afterwards(self):
        with patch("django.utils.timezone.now", return_value=T0):
            pk = self.create(is_draft=True)
            self.finalize(pk)
        with patch("django.utils.timezone.now", return_value=T0 + timedelta(hours=5)):
            for response in (self.client.patch(detail(pk), {"is_draft": False}, format="json"),
                             self.client.delete(detail(pk))):
                self.assertEqual(response.status_code, 409)
            self.create(day="2026-03-10")
        self.assertEqual(self.finalized_at(pk), T0)

    def test_server_time_is_exposed_as_read_only_metadata(self):
        # Report ordering contract approved after B7.2; input/immutability
        # protections above remain unchanged.
        with patch("django.utils.timezone.now", return_value=T0):
            response = self.client.post(WEB, self.body(), format="json")
        self.assertIn("finalized_at", response.data)
        self.assertEqual(response.data["finalized_at"], "2026-03-10T10:00:00+08:00")


@override_settings(USE_SEED_DATA=False)
class CurrentInspectionSelectorTests(Fixture, TestCase):
    def test_same_date_later_finalized_wins_over_higher_id(self):
        low, high = self.saved(), self.saved()
        self.stamp(low, T0 + timedelta(hours=2), T0)
        self.stamp(high, T0 + timedelta(hours=1), T0 + timedelta(minutes=30))
        self.assertEqual(self.current(), low.pk)

    def test_legacy_rows_fall_back_to_created_at(self):
        legacy, new = self.saved(), self.saved()
        self.stamp(legacy, None, T0 + timedelta(hours=3))
        self.stamp(new, T0 + timedelta(hours=2), T0)
        self.assertEqual(self.current(), legacy.pk)
        self.stamp(new, T0 + timedelta(hours=4), T0)
        self.assertEqual(self.current(), new.pk)

    def test_equal_times_higher_id_wins(self):
        low, high = self.saved(), self.saved()
        for inspection in (low, high):
            self.stamp(inspection, T0, T0)
        self.assertEqual(self.current(), high.pk)

    def test_inspection_date_comes_first(self):
        older, newer = self.saved("2026-03-01"), self.saved("2026-03-10")
        self.stamp(newer, T0, T0)
        self.stamp(older, T0 + timedelta(days=5), T0)
        self.assertEqual(self.current(), newer.pk)

    def test_drafts_and_other_establishments_are_ignored(self):
        final = self.saved("2026-03-01")
        self.saved("2026-03-20", draft=True)
        self.saved("2026-03-25", record=self.other)
        self.assertEqual(self.current(), final.pk)

    def test_none_without_a_finalized_inspection(self):
        self.saved(draft=True)
        self.assertIsNone(self.current())

    def test_older_date_finalization_does_not_become_current(self):
        newer = self.create(day="2026-03-10")
        draft = self.create(day="2026-03-01", is_draft=True)
        response = self.client.patch(detail(draft), {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'older_than_current')
        self.assertTrue(SanitaryInspection.objects.get(pk=draft).is_draft)
        self.assertEqual(self.current(), newer)

    def test_same_date_draft_finalized_later_becomes_current(self):
        # Unknown legacy provenance is deliberately not fabricated by B5.
        draft = self.saved(draft=True).pk
        self.create()
        self.finalize(draft, "good_standing")
        self.assertEqual(self.current(), draft)

    def rollup(self):
        row = sanitation.attach_establishment_rollups(
            SanitaryEstablishment.objects.filter(pk=self.record.pk))[0]
        return str(row.latest_inspection_date), str(row.latest_inspection_next_due_date)

    def test_rollup_ignores_drafts(self):
        self.saved("2026-03-01", next_due_date="2026-04-01")
        self.saved("2026-03-20", draft=True, next_due_date="2026-09-20")
        self.assertEqual(self.rollup(), ("2026-03-01", "2026-04-01"))

    def test_rollup_uses_the_finalization_tie_break(self):
        draft = self.saved(draft=True, next_due_date="2026-05-05").pk
        self.create(next_due_date="2026-06-06")
        self.finalize(draft)
        self.assertEqual(self.rollup(), ("2026-03-10", "2026-05-05"))

    def test_rollup_keeps_establishments_apart(self):
        self.saved("2026-03-01", next_due_date="2026-04-01")
        self.saved("2026-03-25", record=self.other, next_due_date="2026-04-25")
        self.assertEqual(self.rollup(), ("2026-03-01", "2026-04-01"))

    def test_needs_attention_fallback_uses_the_selector(self):
        self.saved("2026-03-01", next_due_date="2026-04-01")
        self.saved("2026-03-20", draft=True, next_due_date="2026-04-20")
        with patch.object(sanitation, "attach_establishment_rollups", side_effect=list), \
                patch("django.utils.timezone.localdate", return_value=date(2026, 6, 1)):
            rows = sanitation.build_needs_attention_list(
                SanitaryEstablishment.objects.filter(pk=self.record.pk))
        self.assertEqual([(r["latestInspection"], r["nextDueDate"]) for r in rows],
                         [("2026-03-01", "2026-04-01")])


@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY="synthetic-hash-key",
                   TRACKING_CODE_ENCRYPTION_KEY=ENC_KEY)
class SyncSafetyTests(Fixture, TestCase):
    def reset_code(self):
        issue_tracking_code(self.record.pk, self.user)

    def link_resort(self):
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
            tourism_resort=self.make_resort(), tourism_linked_by=self.user, tourism_linked_at=T0)

    def issue_stage(self):
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(enforcement_stage="nov_2")

    def staff_edit(self):
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
            owner_name="Edited Owner", address="Edited address", remarks="Edited",
            permit_number="SYN-EDIT", permit_expiry_date="2027-01-31", has_permit=False)

    def assert_preserved_after_direct_sync(self, change):
        inspection = SanitaryInspection.objects.select_related("establishment").get(
            pk=self.saved(status="violation").pk)
        change()
        before = self.stored()
        sanitation.sync_establishment_after_inspection(inspection)
        self.assert_only_owned_fields_changed(before)

    def assert_only_owned_fields_changed(self, before, record=None):
        after = self.stored(record)
        self.assertEqual(after["compliance_status"], "violation")
        for key in before.keys() - {"compliance_status", "updated_at"}:
            self.assertEqual(after[key], before[key], key)

    def test_tracking_code_reset_is_preserved(self):
        self.assert_preserved_after_direct_sync(self.reset_code)

    def test_tourism_link_is_preserved(self):
        self.assert_preserved_after_direct_sync(self.link_resort)

    def test_enforcement_stage_is_preserved(self):
        self.assert_preserved_after_direct_sync(self.issue_stage)

    def test_staff_edit_is_preserved(self):
        self.assert_preserved_after_direct_sync(self.staff_edit)

    def test_a_permit_change_is_preserved_by_a_violation(self):
        self.assert_preserved_after_direct_sync(
            lambda: SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
                permit_status="renewal_due"))

    def test_edit_between_load_and_sync_survives_on_every_endpoint(self):
        for target, url in (("sanitation", WEB), ("mobile", MOBILE), ("sanitation", None)):
            with self.subTest(url=url or "draft finalization"):
                SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
                    compliance_status="good_standing", remarks="Original", enforcement_stage="")
                draft = None if url else self.saved(status="violation", draft=True)
                loaded = []

                def edit_then_continue(inspection):
                    loaded.append(inspection.establishment)
                    SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
                        remarks="Edited meanwhile", enforcement_stage="nov_1")
                    sanitation.apply_default_next_due_date(inspection)

                with patch(f"api.views.{target}.apply_default_next_due_date",
                           side_effect=edit_then_continue):
                    if url:
                        self.create(url)
                    else:
                        self.finalize(draft.pk)
                after = self.stored()
                self.assertEqual(len(loaded), 1)
                self.assertEqual((after["compliance_status"], after["remarks"],
                                  after["enforcement_stage"]),
                                 ("violation", "Edited meanwhile", "nov_1"))

    def test_sync_writes_only_the_fields_it_owns(self):
        inspection = self.saved(status="for_completion")
        with CaptureQueriesContext(connection) as queries:
            sanitation.sync_establishment_after_inspection(inspection)
        updates = [q["sql"] for q in queries.captured_queries
                   if q["sql"].startswith('UPDATE "api_sanitaryestablishment"')]
        self.assertEqual(len(updates), 1)
        columns = set(re.findall(r'"(\w+)" = ', updates[0].split(" WHERE ")[0]))
        self.assertEqual(columns, {"compliance_status", "updated_at"})

    def test_older_date_finalization_changes_nothing(self):
        self.create(day="2026-03-10", status="good_standing")
        notified = Notification.objects.count()
        before = self.stored()
        for url in (WEB, MOBILE, None):
            with self.subTest(url=url or "draft finalization"):
                if url:
                    response = self.client.post(url, self.body(day="2026-03-01"), format="json")
                else:
                    draft = self.create(day="2026-03-01", is_draft=True)
                    response = self.client.patch(detail(draft), {'is_draft': False}, format='json')
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data['code'], 'older_than_current')
                self.assertEqual(self.stored(), before)
                self.assertEqual(Notification.objects.count(), notified)

    def test_older_date_violation_notifies_nobody(self):
        self.create(day="2026-03-10", status="good_standing")
        with patch("api.services.notifications.notify_violation") as notify:
            response = self.client.post(WEB, self.body(day="2026-03-01", status="violation"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'older_than_current')
        notify.assert_not_called()

    def test_direct_sync_of_a_non_current_inspection_changes_nothing(self):
        older = self.saved("2026-03-01", status="violation")
        self.saved("2026-03-10")
        before = self.stored()
        sanitation.sync_establishment_after_inspection(older)
        self.assertEqual(self.stored(), before)

    def test_newer_and_same_date_later_inspections_still_apply(self):
        self.second_requirement()
        self.create(day="2026-03-01", status="violation")
        self.create(day="2026-03-10", status="for_completion")
        self.assertEqual(self.stored()["compliance_status"], "for_completion")
        self.create(day="2026-03-10", status="violation")
        self.assertEqual(self.stored()["compliance_status"], "violation")

    def test_status_is_applied_and_the_permit_is_never_changed(self):
        cases = (
            ("good_standing", "", "conditional", "conditional"),
            ("upcoming", "", "active", "active"),
            ("for_completion", "", "active", "active"),
            ("violation", "", "renewal_due", "renewal_due"),
            ("good_standing", "", "suspended", "suspended"),
            ("good_standing", "suspension", "suspended", "suspended"),
            ("violation", "suspension", "active", "active"),  # B4d: the sync writes no permit, even here.
        )
        for status, stage, permit, expected in cases:
            with self.subTest(status=status, stage=stage, permit=permit):
                inspection = self.saved(status=status)
                SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
                    enforcement_stage=stage, permit_status=permit, updated_at=T0)
                # Freshly loaded, so this pins the behaviour rather than the stale-copy fix.
                sanitation.sync_establishment_after_inspection(
                    SanitaryInspection.objects.get(pk=inspection.pk))
                after = self.stored()
                self.assertEqual((after["compliance_status"], after["permit_status"],
                                  after["enforcement_stage"]), (status, expected, stage))
                self.assertGreater(after["updated_at"], T0)

    def test_reassigned_draft_syncs_only_its_new_establishment(self):
        draft = self.saved(status="violation", draft=True)
        source, target = self.stored(), self.stored(self.other)
        response = self.client.patch(detail(draft.pk), {
            "establishment": self.other.pk, "is_draft": False,
            "status_after_inspection": "violation"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.stored(), source)
        self.assert_only_owned_fields_changed(target, self.other)

    def test_malformed_body_keeps_its_previous_answers(self):
        draft, final = self.saved(draft=True), self.saved()
        for pk, expected in ((draft.pk, 400), (final.pk, 409)):
            response = self.client.patch(detail(pk), "{not json", content_type="application/json")
            self.assertEqual(response.status_code, expected)


class LockRecorder:
    """Order of evaluated FOR UPDATE querysets and of inspection writes."""

    def __init__(self):
        self.events = []

    @contextmanager
    def record(self):
        events, original = self.events, QuerySet._fetch_all

        def fetch(queryset):
            fresh = queryset._result_cache is None and queryset.query.select_for_update
            original(queryset)
            if fresh:
                events.append(("lock", queryset.model.__name__,
                               tuple(getattr(row, "pk", None) for row in queryset._result_cache)))

        def statement(execute, sql, params, many, context):
            if re.match(r'(INSERT INTO|UPDATE|DELETE FROM) "api_sanitaryinspection', str(sql)):
                events.append(("write", "SanitaryInspection", ()))
            return execute(sql, params, many, context)

        with patch.object(QuerySet, "_fetch_all", fetch), connection.execute_wrapper(statement):
            yield self


class LockAssertions:
    def assert_establishment_first(self, recorder, establishments, existing=True, writes=True):
        events = recorder.events
        self.assertTrue(events, "No lock or write recorded")
        self.assertEqual(events[0],
                         ("lock", "SanitaryEstablishment", tuple(sorted(establishments))))
        kinds = [event[:2] for event in events]
        wrote = ("write", "SanitaryInspection")
        locked = ("lock", "SanitaryInspection")
        self.assertEqual(wrote in kinds, writes)
        if existing:
            self.assertIn(locked, kinds)
            if writes:
                self.assertLess(kinds.index(locked), kinds.index(wrote))


@override_settings(USE_SEED_DATA=False)
class LockOrderTests(Fixture, LockAssertions, TestCase):
    def check(self, request, expected, establishments=None, existing=True, writes=True):
        recorder = LockRecorder()
        with recorder.record():
            response = request()
        self.assertEqual(response.status_code, expected)
        self.assert_establishment_first(
            recorder, establishments or [self.record.pk], existing, writes)

    def test_web_create(self):
        self.check(lambda: self.client.post(WEB, self.body(), format="json"), 201, existing=False)

    def test_web_draft_create(self):
        self.check(lambda: self.client.post(WEB, self.body(is_draft=True), format="json"), 201,
                   existing=False)

    def test_mobile_create(self):
        self.check(lambda: self.client.post(MOBILE, self.body(), format="json"), 201, existing=False)

    def test_mobile_draft_create(self):
        self.check(lambda: self.client.post(MOBILE, self.body(is_draft=True), format="json"), 201,
                   existing=False)

    def test_draft_edit(self):
        url = detail(self.saved(draft=True).pk)
        self.check(lambda: self.client.patch(url, {"remarks": "Edit"}, format="json"), 200)

    def test_finalize(self):
        url = detail(self.saved(draft=True).pk)
        self.check(lambda: self.client.patch(
            url, {"is_draft": False, "status_after_inspection": "violation"}, format="json"), 200)

    def test_put(self):
        draft = self.saved(draft=True)
        body = self.body(is_draft=True, checklist_items=[{
            "id": draft.checklist_items.get().pk, "requirement_name": "Requirement A",
            "is_complied": False}])
        self.check(lambda: self.client.put(detail(draft.pk), body, format="json"), 200)

    def test_draft_delete(self):
        url = detail(self.saved(draft=True).pk)
        self.check(lambda: self.client.delete(url), 204)

    def test_finalized_refusal(self):
        url = detail(self.saved().pk)
        self.check(lambda: self.client.delete(url), 409, writes=False)

    def test_reassignment_locks_both_in_id_order(self):
        both = [self.record.pk, self.other.pk]
        for source, target in ((self.record, self.other), (self.other, self.record)):
            with self.subTest(source=source.pk):
                url = detail(self.saved(draft=True, record=source).pk)
                self.check(lambda: self.client.patch(
                    url, {"establishment": target.pk}, format="json"), 200, both)


@skipUnless(apps.is_installed("django.contrib.admin"), "Requires django.contrib.admin")
@override_settings(USE_SEED_DATA=False, STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class AdminLockOrderTests(Fixture, LockAssertions, TestCase):
    def setUp(self):
        super().setUp()
        self.draft = self.saved(draft=True)
        self.client = Client()
        self.client.force_login(User.objects.create_superuser("current_super", password=None))

    def check(self, url, body, establishments=None, writes=True):
        recorder = LockRecorder()
        with recorder.record():
            response = self.client.post(url, body)
        self.assertEqual(response.status_code, 302)
        self.assert_establishment_first(
            recorder, establishments or [self.record.pk], writes=writes)

    def form(self, establishment):
        row = self.draft.checklist_items.get()
        prefix = "checklist_items-"
        return {
            "establishment": establishment.pk, "inspector_name": "Admin inspector",
            "inspection_date": "2026-03-10", "next_due_date": "", "findings": "", "remarks": "",
            "photo_documentation": "", "status_after_inspection": "for_completion", "_save": "Save",
            prefix + "TOTAL_FORMS": 1, prefix + "INITIAL_FORMS": 1, prefix + "MIN_NUM_FORMS": 0,
            prefix + "MAX_NUM_FORMS": 1000, prefix + "0-id": row.pk,
            prefix + "0-inspection": self.draft.pk, prefix + "0-requirement_name": row.requirement_name,
            prefix + "0-notes": row.notes,
        }

    def test_admin_draft_edit(self):
        self.check(f"/admin/api/sanitaryinspection/{self.draft.pk}/change/", self.form(self.record))
        self.assertIsNone(self.finalized_at(self.draft.pk))

    def test_admin_reassignment(self):
        self.check(f"/admin/api/sanitaryinspection/{self.draft.pk}/change/", self.form(self.other),
                   [self.record.pk, self.other.pk])

    def test_admin_draft_delete(self):
        self.check(f"/admin/api/sanitaryinspection/{self.draft.pk}/delete/", {"post": "yes"})

    def test_admin_row_edit(self):
        row = self.draft.checklist_items.get()
        self.check(f"/admin/api/sanitaryinspectionchecklistitem/{row.pk}/change/", {
            "inspection": self.draft.pk, "requirement_name": row.requirement_name,
            "notes": "Edited", "_save": "Save"})


class Migration0083Tests(TransactionTestCase):
    def test_0083_adds_and_removes_only_finalized_at_without_backfill(self):
        executor = MigrationExecutor(connection)
        before = [("api", "0082_sanitaryestablishment_tracking_code_encrypted")]
        after = [key for key in executor.loader.graph.nodes
                 if key[0] == "api" and key[1].startswith("0083")]
        self.assertEqual(len(after), 1, "Migration 0083 is missing")
        self.assertEqual(executor.loader.graph.node_map[after[0]].parents,
                         {executor.loader.graph.node_map[before[0]]})
        leaves = executor.loader.graph.leaf_nodes()
        table = SanitaryInspection._meta.db_table

        def columns():
            with connection.cursor() as cursor:
                return {c.name for c in connection.introspection.get_table_description(cursor, table)}

        try:
            executor.migrate(before)
            without = columns()
            self.assertNotIn("finalized_at", without)
            old = MigrationExecutor(connection).loader.project_state(before).apps
            kind = old.get_model("api", "SanitaryBusinessType").objects.create(name="Synthetic 0083")
            record = old.get_model("api", "SanitaryEstablishment").objects.create(
                business_name="Synthetic 0083", owner_name="Owner", business_type=kind,
                barangay="Daungan", address="Synthetic")
            Inspection = old.get_model("api", "SanitaryInspection")
            inspection = Inspection.objects.create(
                establishment=record, inspector_name="Legacy", inspection_date="2026-01-01")
            original = Inspection.objects.values().get(pk=inspection.pk)

            MigrationExecutor(connection).migrate(after)
            self.assertEqual(columns() - without, {"finalized_at"})
            new = MigrationExecutor(connection).loader.project_state(after).apps
            row = new.get_model("api", "SanitaryInspection").objects.values().get(pk=inspection.pk)
            self.assertIsNone(row.pop("finalized_at"))
            self.assertEqual(row, original)

            MigrationExecutor(connection).migrate(before)
            self.assertEqual(columns(), without)
            self.assertEqual(Inspection.objects.values().get(pk=inspection.pk), original)
        finally:
            MigrationExecutor(connection).migrate(leaves)


@skipUnless(connection.vendor == "postgresql", "Requires an owned, disposable PostgreSQL")
@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY="synthetic-hash-key",
                   TRACKING_CODE_ENCRYPTION_KEY=ENC_KEY)
class CurrentInspectionPostgresTests(Fixture, TransactionTestCase):
    """The test holds a row lock, observes the real waiters, then commits."""

    @staticmethod
    def in_thread(work):
        try:
            return work()
        finally:
            connections.close_all()

    def send(self, method, url, body=None):
        return getattr(self.api(), method)(url, body, format="json").status_code

    def wait_for_waiters(self, count):
        deadline = time.monotonic() + 15
        waiting = -1
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                               "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'")
                waiting = cursor.fetchone()[0]
            if waiting >= count:
                break
            time.sleep(0.05)
        self.assertEqual(waiting, count)

    def race(self, *jobs, while_held=None):
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            with transaction.atomic():
                SanitaryEstablishment.objects.select_for_update().get(pk=self.record.pk)
                if while_held:
                    while_held()
                futures = [pool.submit(self.in_thread, job) for job in jobs]
                self.wait_for_waiters(len(jobs))
            return [future.result(timeout=30) for future in futures]

    def finalize_job(self, pk, status="violation"):
        return lambda: self.send(
            "patch", detail(pk), {"is_draft": False, "status_after_inspection": status})

    def test_concurrent_creates_do_not_deadlock_and_current_wins(self):
        self.second_requirement()
        results = self.race(
            lambda: self.send("post", WEB, self.body(status="violation")),
            lambda: self.send("post", MOBILE, self.body(status="for_completion")))
        self.assertEqual(results, [201, 201])
        current = SanitaryInspection.objects.get(pk=self.current())
        self.assertEqual(self.stored()["compliance_status"], current.status_after_inspection)

    def test_waiting_finalization_keeps_a_committed_edit(self):
        draft = self.saved(status="violation", draft=True)
        results = self.race(
            self.finalize_job(draft.pk),
            while_held=lambda: SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
                remarks="Committed edit", enforcement_stage="nov_2", tracking_code_hash="a" * 64))
        self.assertEqual(results, [200])
        after = self.stored()
        self.assertEqual((after["compliance_status"], after["remarks"], after["enforcement_stage"],
                          after["tracking_code_hash"]),
                         ("violation", "Committed edit", "nov_2", "a" * 64))

    def test_waiting_older_inspection_cannot_overwrite_a_newer_one(self):
        def newer_commits_first():
            self.saved("2026-03-10", status="for_completion")
            SanitaryEstablishment.objects.filter(pk=self.record.pk).update(
                compliance_status="for_completion", permit_status="conditional")

        results = self.race(lambda: self.send("post", WEB, self.body(day="2026-03-01")),
                            while_held=newer_commits_first)
        self.assertEqual(results, [201])
        after = self.stored()
        self.assertEqual((after["compliance_status"], after["permit_status"]),
                         ("for_completion", "conditional"))

    def test_same_date_finalizations_end_on_the_current_one(self):
        self.second_requirement()
        first = self.saved(status="violation", draft=True)
        second = self.saved(status="for_completion", draft=True)
        results = self.race(self.finalize_job(first.pk, "violation"),
                            self.finalize_job(second.pk, "for_completion"))
        self.assertEqual(results, [200, 200])
        current = SanitaryInspection.objects.get(pk=self.current())
        self.assertEqual(self.stored()["compliance_status"], current.status_after_inspection)

    def test_finalize_and_delete_of_one_draft_serialize(self):
        draft = self.saved(draft=True)
        results = self.race(self.finalize_job(draft.pk),
                            lambda: self.send("delete", detail(draft.pk)))
        self.assertIn(results, ([200, 409], [404, 204]))

    def test_inspection_tracking_reset_and_tourism_link_do_not_deadlock(self):
        resort = self.make_resort()
        results = self.race(
            lambda: self.send("post", WEB, self.body()),
            lambda: issue_tracking_code(self.record.pk, self.user) and "reset",
            lambda: self.send("post", f"/api/sanitation/tourism-resorts/{resort.pk}/link/",
                              {"establishment_id": self.record.pk, "confirm": True}))
        self.assertEqual(results, [201, "reset", 200])
        after = self.stored()
        self.assertEqual((after["compliance_status"], after["tourism_resort_id"]),
                         ("violation", resort.pk))
        self.assertTrue(after["tracking_code_hash"])

    def test_draft_reassigned_while_waiting_syncs_its_new_establishment(self):
        draft = self.saved(status="violation", draft=True)
        results = self.race(
            self.finalize_job(draft.pk),
            while_held=lambda: SanitaryInspection.objects.filter(pk=draft.pk).update(
                establishment=self.other))
        self.assertEqual(results, [200])
        self.assertEqual(self.stored()["compliance_status"], "good_standing")
        self.assertEqual(self.stored(self.other)["compliance_status"], "violation")
