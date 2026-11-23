"""SAN-28 B5: base inspection check, requirements_changed and date rules.

The race test needs an owned, disposable PostgreSQL.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from api.models import (
    ActivityLog, Notification, SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryInspectionChecklistItem, SanitaryRequirement, UserProfile,
)
from api.services.inspection_rules import today_in_manila

WEB = "/api/sanitation/inspections/"
MOBILE = "/api/mobile/sanitation/inspections/"
ABSENT = object()


def detail(pk):
    return f"{WEB}{pk}/"


class Fixture:
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(
            name="Synthetic B5 type", inspection_frequency="monthly")
        SanitaryRequirement.objects.create(
            business_type=self.kind, permit_size="sp", requirement_name="Requirement A")
        SanitaryRequirement.objects.create(
            business_type=self.kind, permit_size="sp", requirement_name="Requirement B")
        self.record = self.establishment("Alpha")
        self.other = self.establishment("Bravo")
        self.user = User.objects.create_user("synthetic_b5_staff")
        UserProfile.objects.update_or_create(user=self.user, defaults={"role": "sanitation"})
        self.client = self.api()

    def api(self):
        client = APIClient()
        client.force_authenticate(self.user)
        return client

    def establishment(self, name):
        return SanitaryEstablishment.objects.create(
            business_name="Synthetic B5 " + name, owner_name="Synthetic Owner", business_type=self.kind,
            permit_size="sp", barangay="Daungan", address="Synthetic", remarks="Original",
            compliance_status="good_standing", permit_status="active")

    def saved(self, day="2026-03-10", draft=False, record=None, ticks=(True, True), base=None):
        inspection = SanitaryInspection.objects.create(
            establishment=record or self.record, inspector_name="Stored inspector",
            inspection_date=day, status_after_inspection="good_standing", is_draft=draft,
            base_inspection=base)
        for name, tick in zip(("Requirement A", "Requirement B"), ticks):
            inspection.checklist_items.create(requirement_name=name, is_complied=tick)
        return inspection

    def items(self, names=("Requirement A", "Requirement B"), tick=False):
        return [{"requirement_name": name, "is_complied": tick} for name in names]

    def body(self, day="2026-03-10", base=ABSENT, items=None, draft=False, record=None):
        body = {
            "establishment": (record or self.record).pk, "inspection_date": day, "is_draft": draft,
            "checklist_items": self.items() if items is None else items,
        }
        if base is not ABSENT:
            body["base_inspection_id"] = base
        return body

    def snapshot(self):
        return (
            list(SanitaryInspection.objects.order_by("id").values()),
            list(SanitaryInspectionChecklistItem.objects.order_by("id").values()),
            list(SanitaryEstablishment.objects.order_by("id").values()),
            ActivityLog.objects.count(), Notification.objects.count(),
        )

    def assert_rejected(self, send, status, code):
        before = self.snapshot()
        response = send()
        self.assertEqual(response.status_code, status, getattr(response, "data", response))
        self.assertEqual(response.json()["code"], code)
        self.assertEqual(self.snapshot(), before, "a rejection wrote something")
        return response.json()

    def post(self, url, body):
        return lambda: self.client.post(url, body, format="json")

    def base_of(self, pk):
        return SanitaryInspection.objects.values_list("base_inspection_id", flat=True).get(pk=pk)


@override_settings(USE_SEED_DATA=False)
class BaseInspectionTests(Fixture, TestCase):
    def test_matching_base_is_accepted_and_stored_on_web_and_mobile(self):
        current = self.saved()
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                base = SanitaryInspection.objects.filter(
                    establishment=self.record, is_draft=False).order_by("-id").first()
                response = self.client.post(url, self.body(base=base.pk), format="json")
                self.assertEqual(response.status_code, 201, response.data)
                self.assertEqual(self.base_of(response.data["id"]), base.pk)
        self.assertNotEqual(current.pk, SanitaryInspection.objects.order_by("-id").first().pk)

    def test_null_base_without_any_inspection_is_accepted(self):
        response = self.client.post(WEB, self.body(base=None), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(self.base_of(response.data["id"]))

    def test_stale_base_is_409_with_the_current_inspection_on_web_and_mobile(self):
        old = self.saved("2026-03-01")
        current = self.saved("2026-03-05")
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                body = self.assert_rejected(
                    self.post(url, self.body(base=old.pk)), 409, "inspection_state_changed")
                self.assertEqual(body["current_inspection_id"], current.pk)
                self.assertEqual(body["current_inspection_date"], "2026-03-05")
                self.assertTrue(body["detail"])

    def test_null_base_when_an_inspection_exists_is_409(self):
        current = self.saved()
        body = self.assert_rejected(self.post(WEB, self.body(base=None)), 409, "inspection_state_changed")
        self.assertEqual(body["current_inspection_id"], current.pk)

    def test_base_from_another_establishment_is_409(self):
        self.saved()
        elsewhere = self.saved(record=self.other)
        self.assert_rejected(self.post(WEB, self.body(base=elsewhere.pk)), 409, "inspection_state_changed")

    def test_unknown_base_is_409_and_none_after_an_inspection_reports_null_current(self):
        body = self.assert_rejected(self.post(WEB, self.body(base=999999)), 409, "inspection_state_changed")
        self.assertIsNone(body["current_inspection_id"])
        self.assertIsNone(body["current_inspection_date"])

    def test_retry_after_a_lost_response_is_409_and_creates_no_duplicate(self):
        base = self.saved()
        first = self.client.post(WEB, self.body(base=base.pk), format="json")
        self.assertEqual(first.status_code, 201, first.data)
        body = self.assert_rejected(self.post(WEB, self.body(base=base.pk)), 409, "inspection_state_changed")
        self.assertEqual(body["current_inspection_id"], first.data["id"])
        self.assertEqual(SanitaryInspection.objects.filter(establishment=self.record).count(), 2)

    def test_new_drafts_reject_a_stale_declared_base(self):
        base = self.saved()
        self.saved("2026-03-11")  # Newer than the base: a draft may still be saved.
        self.assert_rejected(self.post(WEB, self.body(base=base.pk, draft=True)),
                             409, "inspection_state_changed")

    def test_a_draft_cannot_store_a_base_that_is_not_its_establishments_finalized_inspection(self):
        elsewhere = self.saved(record=self.other)
        draft = self.saved(draft=True)
        for base in (elsewhere.pk, draft.pk, 999999):
            with self.subTest(base=base):
                before = self.snapshot()
                response = self.client.post(WEB, self.body(base=base, draft=True), format="json")
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn("base_inspection_id", response.data)
                self.assertEqual(self.snapshot(), before)

    def test_draft_edit_cannot_replace_its_stored_base(self):
        old = self.saved("2026-03-01")
        current = self.saved("2026-03-05")
        draft = self.saved("2026-03-10", draft=True, base=old)
        response = self.client.patch(detail(draft.pk), {"base_inspection_id": current.pk}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.base_of(draft.pk), old.pk)

    def test_finalizing_a_draft_uses_its_stored_base(self):
        base = self.saved("2026-03-01")
        draft = self.saved("2026-03-10", draft=True, base=base)
        for method in ("patch", "put"):
            with self.subTest(method=method):
                body = {"is_draft": False} if method == "patch" else self.body()
                response = getattr(self.client, method)(detail(draft.pk), body, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                SanitaryInspection.objects.filter(pk=draft.pk).update(is_draft=True, finalized_at=None)

    def test_finalizing_a_draft_whose_stored_base_is_stale_is_409(self):
        base = self.saved("2026-03-01")
        draft = self.saved("2026-03-10", draft=True, base=base)
        newer = self.saved("2026-03-05")
        for method, body in (("patch", {"is_draft": False}), ("put", self.body())):
            with self.subTest(method=method):
                answer = self.assert_rejected(
                    lambda: getattr(self.client, method)(detail(draft.pk), body, format="json"),
                    409, "inspection_state_changed")
                self.assertEqual(answer["current_inspection_id"], newer.pk)
        self.assertTrue(SanitaryInspection.objects.get(pk=draft.pk).is_draft)

    def test_a_sent_base_cannot_override_the_stored_one_when_finalizing(self):
        old = self.saved("2026-03-01")
        current = self.saved("2026-03-05")
        draft = self.saved("2026-03-10", draft=True, base=old)
        response = self.client.patch(
            detail(draft.pk), {"is_draft": False, "base_inspection_id": current.pk}, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.base_of(draft.pk), old.pk)

        self.assertTrue(SanitaryInspection.objects.get(pk=draft.pk).is_draft)

    def test_a_reassigned_draft_is_rejected_without_writes(self):
        base = self.saved("2026-03-01")
        draft = self.saved("2026-03-10", draft=True, base=base)
        before = self.snapshot()
        response = self.client.patch(detail(draft.pk),
            {"is_draft": False, "establishment": self.other.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.snapshot(), before)

    def test_stored_provenance_is_readable_in_responses(self):
        base = self.saved()
        response = self.client.post(WEB, self.body(base=base.pk), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["base_inspection_id"], base.pk)
        self.assertNotIn("base_inspection", response.data)
        listed = self.client.get(detail(response.data["id"])).data
        self.assertEqual(listed["base_inspection_id"], base.pk)
        self.assertNotIn("base_inspection", listed)

    def test_a_stale_mobile_photo_submission_stores_no_file(self):
        old = self.saved("2026-03-01")
        self.saved("2026-03-05")
        photo = SimpleUploadedFile("inspection.jpg", b"\xff\xd8\xff synthetic", "image/jpeg")
        body = {"establishment": self.record.pk, "inspection_date": "2026-03-10", "is_draft": "false",
                "base_inspection_id": str(old.pk), "photo": photo}
        with patch("api.views.mobile.save_image_file", return_value="synthetic.jpg") as save:
            self.assert_rejected(lambda: self.client.post(MOBILE, body, format="multipart"),
                                 409, "inspection_state_changed")
        save.assert_not_called()


@override_settings(USE_SEED_DATA=False)
class OldClientTests(Fixture, TestCase):
    """No base sent: the earlier behaviour (apart from the date rules, which apply to everyone)."""

    def test_create_without_a_base_is_unchecked_on_web_and_mobile(self):
        self.saved("2026-03-01")
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                response = self.client.post(url, self.body(), format="json")
                self.assertEqual(response.status_code, 201, response.data)
                self.assertIsNone(self.base_of(response.data["id"]))

    def test_a_draft_without_a_base_finalizes_after_a_newer_finalization(self):
        draft = self.saved("2026-03-10", draft=True)
        self.saved("2026-03-05")
        response = self.client.patch(detail(draft.pk), {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def test_missing_requirements_still_count_unchecked(self):
        response = self.client.post(
            WEB, self.body(items=self.items(("Requirement A",), tick=True)), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status_after_inspection"], "for_completion")


@override_settings(USE_SEED_DATA=False)
class RequirementsChangedTests(Fixture, TestCase):
    def test_a_new_client_must_send_every_current_requirement(self):
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                body = self.assert_rejected(
                    self.post(url, self.body(base=None, items=self.items(("Requirement A",)))),
                    409, "requirements_changed")
                self.assertIn(self.kind.name, body["detail"])

    def test_a_renamed_requirement_is_requirements_changed(self):
        items = self.items(("Requirement A", "Old wording"))
        self.assert_rejected(self.post(WEB, self.body(base=None, items=items)), 409, "requirements_changed")

    def test_every_requirement_sent_is_accepted(self):
        response = self.client.post(WEB, self.body(base=None), format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_a_draft_is_saved_without_every_requirement(self):
        response = self.client.post(
            WEB, self.body(base=None, draft=True, items=self.items(("Requirement A",))), format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_finalizing_a_draft_with_a_stored_base_after_the_catalogue_grew(self):
        base = self.saved("2026-03-01")
        draft = self.saved("2026-03-10", draft=True, base=base)
        SanitaryRequirement.objects.create(
            business_type=self.kind, permit_size="sp", requirement_name="Requirement C")
        self.assert_rejected(
            lambda: self.client.patch(detail(draft.pk), {"is_draft": False}, format="json"),
            409, "requirements_changed")
        rows = self.items(("Requirement A", "Requirement B", "Requirement C"), tick=True)
        saved = {row.requirement_name: row.pk for row in draft.checklist_items.all()}
        for row in rows:
            if row["requirement_name"] in saved:
                row["id"] = saved[row["requirement_name"]]
        response = self.client.patch(
            detail(draft.pk), {"is_draft": False, "checklist_items": rows}, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def test_the_state_check_comes_first(self):
        self.saved()
        self.assert_rejected(
            self.post(WEB, self.body(base=None, items=self.items(("Requirement A",)))),
            409, "inspection_state_changed")


@override_settings(USE_SEED_DATA=False)
class DateRuleTests(Fixture, TestCase):
    def tomorrow(self):
        return (today_in_manila() + timedelta(days=1)).isoformat()

    def test_today_is_accepted(self):
        response = self.client.post(WEB, self.body(day=today_in_manila().isoformat()), format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_a_future_date_is_rejected_final_or_draft_on_web_and_mobile(self):
        for url in (WEB, MOBILE):
            for draft in (False, True):
                with self.subTest(url=url, draft=draft):
                    body = self.assert_rejected(
                        self.post(url, self.body(day=self.tomorrow(), draft=draft)),
                        400, "future_inspection_date")
                    self.assertIn(today_in_manila().isoformat(), body["detail"])

    def test_a_draft_cannot_be_moved_to_a_future_date(self):
        draft = self.saved(draft=True)
        self.assert_rejected(
            lambda: self.client.patch(detail(draft.pk), {"inspection_date": self.tomorrow()}, format="json"),
            400, "future_inspection_date")

    def test_finalizing_a_legacy_future_dated_draft_is_rejected(self):
        draft = self.saved(self.tomorrow(), draft=True)
        self.assert_rejected(
            lambda: self.client.patch(detail(draft.pk), {"is_draft": False}, format="json"),
            400, "future_inspection_date")

    def test_today_is_judged_in_manila(self):
        # 20:00 UTC on 10 March is 04:00 on 11 March in Manila.
        with patch("django.utils.timezone.now",
                   return_value=datetime(2026, 3, 10, 20, 0, tzinfo=dt_timezone.utc)):
            self.assertEqual(today_in_manila().isoformat(), "2026-03-11")
            response = self.client.post(WEB, self.body(day="2026-03-11"), format="json")
            self.assertEqual(response.status_code, 201, response.data)
            self.assert_rejected(self.post(WEB, self.body(day="2026-03-12")), 400, "future_inspection_date")

    def test_older_than_current_is_rejected_on_web_and_mobile(self):
        self.saved("2026-03-10")
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                body = self.assert_rejected(
                    self.post(url, self.body(day="2026-03-09")), 400, "older_than_current")
                self.assertIn("2026-03-10", body["detail"])

    def test_same_date_is_accepted(self):
        self.saved("2026-03-10")
        response = self.client.post(WEB, self.body(day="2026-03-10"), format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_an_older_draft_may_be_saved_but_not_finalized(self):
        self.saved("2026-03-10")
        response = self.client.post(WEB, self.body(day="2026-03-01", draft=True), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assert_rejected(
            lambda: self.client.patch(detail(response.data["id"]), {"is_draft": False}, format="json"),
            400, "older_than_current")
        self.assertTrue(SanitaryInspection.objects.get(pk=response.data["id"]).is_draft)

    def test_drafts_do_not_count_as_current(self):
        self.saved("2026-03-10", draft=True)
        response = self.client.post(WEB, self.body(day="2026-03-01"), format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_a_future_dated_mobile_photo_submission_stores_no_file(self):
        photo = SimpleUploadedFile("inspection.jpg", b"\xff\xd8\xff synthetic", "image/jpeg")
        body = {"establishment": self.record.pk, "inspection_date": self.tomorrow(), "is_draft": "true",
                "photo": photo}
        with patch("api.views.mobile.save_image_file", return_value="synthetic.jpg") as save:
            self.assert_rejected(lambda: self.client.post(MOBILE, body, format="multipart"),
                                 400, "future_inspection_date")
        save.assert_not_called()


class Migration0084Tests(TransactionTestCase):
    def test_0084_adds_and_removes_only_base_inspection(self):
        executor = MigrationExecutor(connection)
        before = [("api", "0083_sanitaryinspection_finalized_at")]
        after = [key for key in executor.loader.graph.nodes
                 if key[0] == "api" and key[1].startswith("0084")]
        self.assertEqual(len(after), 1, "Migration 0084 is missing")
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
            old = MigrationExecutor(connection).loader.project_state(before).apps
            kind = old.get_model("api", "SanitaryBusinessType").objects.create(name="Synthetic 0084")
            record = old.get_model("api", "SanitaryEstablishment").objects.create(
                business_name="Synthetic 0084", owner_name="Owner", business_type=kind,
                barangay="Daungan", address="Synthetic")
            Inspection = old.get_model("api", "SanitaryInspection")
            inspection = Inspection.objects.create(
                establishment=record, inspector_name="Legacy", inspection_date="2026-01-01")
            original = Inspection.objects.values().get(pk=inspection.pk)

            MigrationExecutor(connection).migrate(after)
            self.assertEqual(columns() - without, {"base_inspection_id"})
            new = MigrationExecutor(connection).loader.project_state(after).apps
            row = new.get_model("api", "SanitaryInspection").objects.values().get(pk=inspection.pk)
            self.assertIsNone(row.pop("base_inspection_id"))
            self.assertEqual(row, original)

            MigrationExecutor(connection).migrate(before)
            self.assertEqual(columns(), without)
            self.assertEqual(Inspection.objects.values().get(pk=inspection.pk), original)
        finally:
            MigrationExecutor(connection).migrate(leaves)


@skipUnless(connection.vendor == "postgresql", "Requires an owned, disposable PostgreSQL")
@override_settings(USE_SEED_DATA=False)
class InspectionWriteSafetyPostgresTests(Fixture, TransactionTestCase):
    """The test holds the establishment lock, observes the real waiters, then commits."""

    @staticmethod
    def in_thread(work):
        try:
            return work()
        finally:
            connections.close_all()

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

    def race(self, *jobs):
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            with transaction.atomic():
                SanitaryEstablishment.objects.select_for_update().get(pk=self.record.pk)
                futures = [pool.submit(self.in_thread, job) for job in jobs]
                self.wait_for_waiters(len(jobs))
            return [future.result(timeout=30) for future in futures]

    def send(self, method, url, body):
        response = getattr(self.api(), method)(url, body, format="json")
        return response.status_code, response.json().get("code")

    def test_two_finalizations_from_one_base_exactly_one_wins(self):
        base = self.saved()
        results = self.race(
            lambda: self.send("post", WEB, self.body(base=base.pk)),
            lambda: self.send("post", MOBILE, self.body(base=base.pk)))
        self.assertEqual(sorted(results, key=lambda result: result[0]),
                         [(201, None), (409, "inspection_state_changed")])
        self.assertEqual(SanitaryInspection.objects.filter(establishment=self.record).count(), 2)

    def test_two_draft_finalizations_from_one_base_exactly_one_wins(self):
        base = self.saved()
        first = self.saved("2026-03-11", draft=True, base=base)
        second = self.saved("2026-03-11", draft=True, base=base)
        results = self.race(
            lambda: self.send("patch", detail(first.pk), {"is_draft": False}),
            lambda: self.send("patch", detail(second.pk), {"is_draft": False}))
        self.assertEqual(sorted(results, key=lambda result: result[0]),
                         [(200, None), (409, "inspection_state_changed")])
        self.assertEqual(SanitaryInspection.objects.filter(is_draft=True).count(), 1)


@override_settings(USE_SEED_DATA=False)
class CorrectedProvenanceRedTests(Fixture, TestCase):
    def test_known_empty_draft_conflicts_after_another_finalization(self):
        draft = self.client.post(WEB, self.body(base=None, draft=True), format="json")
        self.assertEqual(draft.status_code, 201)
        first = self.client.post(WEB, self.body(base=None), format="json")
        self.assertEqual(first.status_code, 201)
        before = self.snapshot()
        response = self.client.patch(detail(draft.data["id"]), {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "inspection_state_changed")
        self.assertEqual(self.snapshot(), before)

    def test_known_base_cannot_be_cleared_into_legacy_mode(self):
        base = self.saved("2026-03-01")
        draft = self.saved("2026-03-10", draft=True, base=base)
        self.saved("2026-03-05")
        before = self.snapshot()
        response = self.client.patch(detail(draft.pk), {"base_inspection_id": None}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.snapshot(), before)

    def test_reassignment_cannot_keep_another_establishments_base(self):
        base = self.saved("2026-03-01")
        draft = self.saved("2026-03-10", draft=True, base=base)
        before = self.snapshot()
        response = self.client.patch(detail(draft.pk), {"establishment": self.other.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.snapshot(), before)


@override_settings(USE_SEED_DATA=False)
class CorrectedCatalogueAndOrderingRedTests(Fixture, TestCase):
    def test_catalogue_removal_is_a_conflict_for_a_known_base_draft(self):
        base = self.saved("2026-03-01")
        draft = self.client.post(WEB, self.body(base=base.pk, draft=True), format="json")
        self.assertEqual(draft.status_code, 201)
        SanitaryRequirement.objects.filter(business_type=self.kind, requirement_name="Requirement B").delete()
        before = self.snapshot()
        response = self.client.patch(detail(draft.data["id"]), {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "requirements_changed")
        self.assertEqual(self.snapshot(), before)

    def test_lower_id_draft_cannot_finalize_behind_current_at_exact_timestamp_tie(self):
        draft = self.saved("2026-03-10", draft=True)
        current = self.saved("2026-03-10")
        stamp = datetime(2026, 3, 10, 4, tzinfo=dt_timezone.utc)
        SanitaryInspection.objects.filter(pk=current.pk).update(finalized_at=stamp)
        SanitaryInspection.objects.filter(pk=draft.pk).update(base_inspection_id=current.pk)
        before = self.snapshot()
        with patch("django.utils.timezone.now", return_value=stamp):
            response = self.client.patch(detail(draft.pk), {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "older_than_current")
        self.assertEqual(self.snapshot(), before)


@override_settings(USE_SEED_DATA=False)
class CapturedDraftTests(Fixture, TestCase):
    def new_draft(self):
        response = self.client.post(WEB, self.body(draft=True), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return SanitaryInspection.objects.get(pk=response.data['id'])

    def test_new_draft_without_client_base_captures_actual_existing_state(self):
        base = self.saved()
        draft = self.new_draft()
        self.assertEqual(draft.base_inspection_id, base.pk)
        self.assertFalse(draft.base_inspection_known_empty)
        self.assertEqual(draft.expected_requirement_catalogue['version'], 1)

    def test_resume_retains_empty_base_and_expected_catalogue(self):
        draft = self.new_draft()
        expected = draft.expected_requirement_catalogue
        self.assertTrue(draft.base_inspection_known_empty)
        self.saved()
        response = self.client.patch(detail(draft.pk), {'remarks': 'Explicit edit'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['base_inspection_known_empty'])
        self.assertEqual(response.data['expected_requirement_catalogue'], expected)
        self.assert_rejected(lambda: self.client.patch(detail(draft.pk), {'is_draft': False}, format='json'),
                             409, 'inspection_state_changed')

    def test_client_cannot_overwrite_server_owned_metadata(self):
        draft = self.new_draft()
        expected = draft.expected_requirement_catalogue
        response = self.client.patch(detail(draft.pk), {'base_inspection_known_empty': False,
            'expected_requirement_catalogue': {'forged': True}}, format='json')
        self.assertEqual(response.status_code, 200)
        draft.refresh_from_db()
        self.assertTrue(draft.base_inspection_known_empty)
        self.assertEqual(draft.expected_requirement_catalogue, expected)

    def test_unknown_legacy_draft_is_not_fabricated_on_resume_or_finalization(self):
        draft = self.saved(draft=True)
        self.saved('2026-03-05')
        for body in ({'remarks': 'Edit legacy'}, {'is_draft': False}):
            response = self.client.patch(detail(draft.pk), body, format='json')
            self.assertEqual(response.status_code, 200, response.data)
        draft.refresh_from_db()
        self.assertIsNone(draft.base_inspection_id)
        self.assertFalse(draft.base_inspection_known_empty)
        self.assertIsNone(draft.expected_requirement_catalogue)

    def test_legacy_base_cannot_be_invented_by_a_client(self):
        draft = self.saved(draft=True)
        base = self.saved('2026-03-05')
        before = self.snapshot()
        response = self.client.patch(detail(draft.pk), {'base_inspection_id': base.pk}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.snapshot(), before)

    def test_catalogue_add_remove_and_rename_conflict_even_after_metadata_edit(self):
        for mutation in ('add', 'remove', 'rename'):
            with self.subTest(mutation=mutation):
                draft = self.new_draft()
                target = SanitaryRequirement.objects.get(business_type=self.kind, requirement_name='Requirement B')
                if mutation == 'add':
                    added = SanitaryRequirement.objects.create(business_type=self.kind, permit_size='sp', requirement_name='C')
                elif mutation == 'remove':
                    target.delete()
                else:
                    target.requirement_name = 'Renamed B'; target.save()
                self.client.patch(detail(draft.pk), {'remarks': 'Resume'}, format='json')
                self.assert_rejected(lambda: self.client.patch(detail(draft.pk), {'is_draft': False}, format='json'),
                                     409, 'requirements_changed')
                if mutation == 'add': added.delete()
                elif mutation == 'remove':
                    SanitaryRequirement.objects.create(business_type=self.kind, permit_size='sp', requirement_name='Requirement B')
                else:
                    target.requirement_name = 'Requirement B'; target.save()

    def test_classification_change_is_a_catalogue_conflict(self):
        draft = self.new_draft()
        other = SanitaryBusinessType.objects.create(name='Different classification')
        for name in ('Requirement A', 'Requirement B'):
            SanitaryRequirement.objects.create(business_type=other, permit_size='sp', requirement_name=name)
        self.record.business_type = other; self.record.save()
        self.assert_rejected(lambda: self.client.patch(detail(draft.pk), {'is_draft': False}, format='json'),
                             409, 'requirements_changed')

    def test_empty_catalogue_is_captured_but_finalization_still_blocked(self):
        SanitaryRequirement.objects.filter(business_type=self.kind).delete()
        response = self.client.post(WEB, self.body(draft=True, items=[]), format='json')
        self.assertEqual(response.status_code, 201)
        draft = SanitaryInspection.objects.get(pk=response.data['id'])
        self.assertEqual(draft.expected_requirement_catalogue['requirements'], [])
        self.assert_rejected(lambda: self.client.patch(detail(draft.pk), {'is_draft': False}, format='json'),
                             400, 'no_requirements_configured')

    def test_permit_size_change_is_a_catalogue_conflict(self):
        draft = self.new_draft()
        for name in ('Requirement A', 'Requirement B'):
            SanitaryRequirement.objects.create(business_type=self.kind, permit_size='large', requirement_name=name)
        self.record.permit_size = 'large'; self.record.save()
        self.assert_rejected(lambda: self.client.patch(detail(draft.pk), {'is_draft': False}, format='json'),
                             409, 'requirements_changed')

    def test_required_flag_change_is_a_catalogue_conflict(self):
        draft = self.new_draft()
        target = SanitaryRequirement.objects.filter(business_type=self.kind).first()
        target.is_required = not target.is_required; target.save()
        self.assert_rejected(lambda: self.client.patch(detail(draft.pk), {'is_draft': False}, format='json'),
                             409, 'requirements_changed')

    def test_admin_cannot_reassign_a_captured_draft(self):
        from api.admin import InspectionDraftForm
        from django.forms import modelform_factory
        draft = self.new_draft()
        before = self.snapshot()
        form_class = modelform_factory(SanitaryInspection, form=InspectionDraftForm,
                                       fields=['establishment'])
        form = form_class(data={'establishment': self.other.pk}, instance=draft)
        self.assertFalse(form.is_valid())
        self.assertIn('establishment', form.errors)
        self.assertEqual(self.snapshot(), before)

    def test_success_preserves_child_rows_and_every_permit_field(self):
        draft = self.new_draft()
        rows = list(draft.checklist_items.order_by('pk').values())
        self.record.permit_status = 'suspended'; self.record.save()
        before = {k: v for k, v in SanitaryEstablishment.objects.values().get(pk=self.record.pk).items()
                  if 'permit' in k or 'enforcement' in k}
        response = self.client.patch(detail(draft.pk), {'is_draft': False}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(list(draft.checklist_items.order_by('pk').values()), rows)
        after = {k: v for k, v in SanitaryEstablishment.objects.values().get(pk=self.record.pk).items()
                 if 'permit' in k or 'enforcement' in k}
        self.assertEqual(after, before)
        self.assertEqual(response.data['status_after_inspection'], 'violation')
        frozen = self.snapshot()
        self.assertEqual(self.client.patch(detail(draft.pk), {'remarks': 'forbidden'}, format='json').status_code, 409)
        self.assertEqual(self.snapshot(), frozen)


class Migration0085Tests(TransactionTestCase):
    def test_additive_metadata_preserves_every_old_column_and_checklist(self):
        before = [('api', '0084_sanitaryinspection_base_inspection')]
        after = [('api', '0085_sanitaryinspection_draft_provenance')]
        executor = MigrationExecutor(connection); leaves = executor.loader.graph.leaf_nodes()
        try:
            executor.migrate(before)
            old = executor.loader.project_state(before).apps
            Kind = old.get_model('api', 'SanitaryBusinessType')
            Record = old.get_model('api', 'SanitaryEstablishment')
            Inspection = old.get_model('api', 'SanitaryInspection')
            Item = old.get_model('api', 'SanitaryInspectionChecklistItem')
            kind = Kind.objects.create(name='Migration 0085 fixture')
            record = Record.objects.create(business_name='Synthetic', owner_name='Synthetic', business_type=kind,
                                           barangay='Daungan', address='Synthetic')
            base = Inspection.objects.create(establishment=record, inspector_name='Original', inspection_date='2026-03-01')
            for is_draft, base_id in ((True, None), (True, base.pk), (False, None)):
                row = Inspection.objects.create(establishment=record, inspector_name='Original',
                    inspection_date='2026-03-10', is_draft=is_draft, base_inspection_id=base_id)
                Item.objects.create(inspection=row, requirement_name=' Legacy name ', is_complied=True, notes=' Exact note ')
            original = list(Inspection.objects.order_by('pk').values()); children = list(Item.objects.order_by('pk').values())
            MigrationExecutor(connection).migrate(after)
            new = MigrationExecutor(connection).loader.project_state(after).apps
            rows = list(new.get_model('api', 'SanitaryInspection').objects.order_by('pk').values())
            for row in rows:
                self.assertFalse(row.pop('base_inspection_known_empty'))
                self.assertIsNone(row.pop('expected_requirement_catalogue'))
            self.assertEqual(rows, original)
            self.assertEqual(list(new.get_model('api', 'SanitaryInspectionChecklistItem').objects.order_by('pk').values()), children)
            MigrationExecutor(connection).migrate(before)
            self.assertEqual(list(Inspection.objects.order_by('pk').values()), original)
        finally:
            MigrationExecutor(connection).migrate(leaves)
