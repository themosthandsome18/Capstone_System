"""SAN-28 B4c: the server computes the inspection status from the checklist."""
import importlib
import itertools
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    Notification, SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryRequirement, UserProfile,
)

WEB = "/api/sanitation/inspections/"
MOBILE = "/api/mobile/sanitation/inspections/"
NAMES = ("Alpha", "Bravo", "Charlie")
GOOD, SOME, NONE = "good_standing", "for_completion", "violation"
OMIT = object()
CASES = (((True, True, True), GOOD), ((True, False, True), SOME), ((False, True, False), SOME),
         ((False, False, False), NONE))


class ComputeInspectionStatusTests(SimpleTestCase):
    def compute(self, catalogue, rows):
        module = importlib.import_module("api.services.requirements")
        function = getattr(module, "compute_inspection_status", None)
        self.assertIsNotNone(function, "compute_inspection_status is missing")
        return function(catalogue, rows)

    def test_all_some_none(self):
        for ticks, expected in CASES:
            with self.subTest(ticks=ticks):
                self.assertEqual(self.compute(NAMES, list(zip(NAMES, ticks))), expected)

    def test_items_without_a_row_count_as_unchecked(self):
        self.assertEqual(self.compute(NAMES, [("Alpha", True)]), SOME)
        self.assertEqual(self.compute(NAMES, [("Alpha", False)]), NONE)
        self.assertEqual(self.compute(NAMES, []), NONE)

    def test_retired_rows_never_count(self):
        self.assertEqual(self.compute(["Alpha"], [("Retired", True)]), NONE)
        self.assertEqual(self.compute(["Alpha"], [("Alpha", True), ("Retired", False)]), GOOD)
        self.assertEqual(self.compute(["Alpha", "Bravo"], [("Retired", True), ("Bravo", True)]), SOME)

    def test_repeats_pair_as_the_matcher_pairs_them(self):
        self.assertEqual(self.compute(["Alpha", " Alpha "], [("Alpha", True)]), SOME)
        self.assertEqual(self.compute(["Alpha", " Alpha "], [("Alpha", True), ("Alpha", True)]), GOOD)
        self.assertEqual(self.compute(["Alpha"], [("Alpha", False), ("Alpha", True)]), NONE)
        self.assertEqual(self.compute(["Alpha"], [("Alpha", True), ("Alpha", False)]), GOOD)

    def test_names_match_trimmed_and_case_sensitively(self):
        self.assertEqual(self.compute([" Alpha "], [("Alpha", True)]), GOOD)
        self.assertEqual(self.compute(["Alpha"], [("alpha", True)]), NONE)

    def test_an_empty_catalogue_is_never_good_and_never_a_violation(self):
        for rows in ([], [("Retired", True)], [("Retired", False)]):
            with self.subTest(rows=rows):
                self.assertEqual(self.compute([], rows), SOME)

    def test_no_other_status_is_ever_produced(self):
        rows = [(name, tick) for name in ("A", "B", "X") for tick in (True, False)]
        for catalogue in ([], ["A"], ["A", "B"], ["A", "A"]):
            for size in range(4):
                for chosen in itertools.product(rows, repeat=size):
                    self.assertIn(self.compute(catalogue, list(chosen)), (GOOD, SOME, NONE))


@override_settings(USE_SEED_DATA=False)
class Fixture(TestCase):
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic status type")
        self.requirements = [self.requirement(name) for name in NAMES]
        self.record = self.establishment()
        self.staff, self.client = self.account("sanitation")
        self.admin, _ = self.account("admin")

    def requirement(self, name, kind=None, size="sp", **values):
        return SanitaryRequirement.objects.create(
            business_type=kind or self.kind, permit_size=size, requirement_name=name, **values)

    def account(self, role):
        user = User.objects.create_user(f"status_{role}")
        UserProfile.objects.update_or_create(user=user, defaults={"role": role})
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        return user, client

    def establishment(self, kind=None, size="sp", **values):
        values = {"compliance_status": "not_yet_inspected", "permit_status": "renewal_due", **values}
        return SanitaryEstablishment.objects.create(
            business_name=f"Synthetic status {SanitaryEstablishment.objects.count()}",
            owner_name="Synthetic Owner", business_type=kind or self.kind, permit_size=size,
            barangay="Daungan", address="Synthetic", **values)

    @staticmethod
    def items(ticks, names=NAMES):
        return [{"requirement_name": n, "is_complied": t} for n, t in zip(names, ticks)]

    def body(self, items, record=None, status=OMIT, **changes):
        body = {"establishment": (record or self.record).pk, "inspection_date": "2026-03-10",
                "is_draft": False, "checklist_items": items, **changes}
        if status is not OMIT:
            body["status_after_inspection"] = status
        return body

    def draft(self, rows=(), record=None, **values):
        values = {"status_after_inspection": GOOD, **values}
        draft = SanitaryInspection.objects.create(
            establishment=record or self.record, inspector_name="Draft inspector",
            inspection_date="2026-03-10", is_draft=True, **values)
        for name, tick in rows:
            draft.checklist_items.create(requirement_name=name, is_complied=tick)
        return draft

    @staticmethod
    def detail(pk):
        return f"{WEB}{pk}/"

    def saved(self, response, expected, code=201):
        self.assertEqual(response.status_code, code, response.content)
        self.assertEqual(response.data["status_after_inspection"], expected)
        self.assertEqual(
            SanitaryInspection.objects.get(pk=response.data["id"]).status_after_inspection, expected)
        return response.data

    def send(self, path, ticks, record=None, status=OMIT, **changes):
        """One finalization through one of the three paths."""
        record = record or self.record
        if path in (WEB, MOBILE):
            return self.client.post(
                path, self.body(self.items(ticks), record, status, **changes), format="json"), 201
        draft = self.draft(zip(NAMES, ticks), record)
        body = {"is_draft": False, **changes}
        if status is not OMIT:
            body["status_after_inspection"] = status
        return self.client.patch(self.detail(draft.pk), body, format="json"), 200


class FinalizationStatusTests(Fixture):
    paths = (WEB, MOBILE, "draft finalization")

    def test_all_some_none_on_every_path(self):
        for path in self.paths:
            for ticks, expected in CASES:
                with self.subTest(path=path, ticks=ticks):
                    response, code = self.send(path, ticks, self.establishment())
                    self.saved(response, expected, code)

    def test_a_manual_status_is_ignored_on_every_path(self):
        manual = (GOOD, SOME, NONE, "upcoming", "no_permit", "not_yet_inspected", "invented", "", None,
                  {"untrusted": "object"}, ["list"], 7)
        for path in self.paths:
            for sent in manual:
                with self.subTest(path=path, sent=sent):
                    response, code = self.send(
                        path, (True, False, False), self.establishment(), status=sent)
                    self.saved(response, SOME, code)

    def test_a_manual_good_standing_cannot_hide_unchecked_items(self):
        for path in self.paths:
            with self.subTest(path=path):
                response, code = self.send(
                    path, (False, False, False), self.establishment(), status=GOOD)
                self.saved(response, NONE, code)

    def test_no_status_is_needed_on_every_path(self):
        for path in self.paths:
            with self.subTest(path=path):
                response, code = self.send(path, (True, True, True), self.establishment())
                self.saved(response, GOOD, code)

    def test_put_finalization(self):
        draft = self.draft(zip(NAMES, (False, False, False)))
        rows = [{"id": row.pk, "requirement_name": row.requirement_name, "is_complied": True}
                for row in draft.checklist_items.order_by("id")]
        self.saved(self.client.put(self.detail(draft.pk), self.body(rows), format="json"), GOOD, 200)

    def test_mobile_multipart(self):
        response = self.client.post(MOBILE, {
            "establishment": self.record.pk, "inspection_date": "2026-03-10",
            "status_after_inspection": GOOD,
            "checklist_items[0]requirement_name": "Alpha", "checklist_items[0]is_complied": "true",
        }, format="multipart")
        self.saved(response, SOME)

    def test_items_without_a_row_count_as_unchecked(self):
        for path in (WEB, MOBILE):
            for tick, expected in ((True, SOME), (False, NONE)):
                with self.subTest(path=path, tick=tick):
                    body = self.body(self.items([tick]), self.establishment(), GOOD)
                    self.saved(self.client.post(path, body, format="json"), expected)

    def test_an_omitted_tick_counts_as_unchecked(self):
        body = self.body([{"requirement_name": name} for name in NAMES], status=GOOD)
        self.saved(self.client.post(WEB, body, format="json"), NONE)

    def test_retired_rows_never_count(self):
        only_retired = self.draft([("Retired", True)])
        self.saved(self.client.patch(self.detail(only_retired.pk), {
            "is_draft": False, "status_after_inspection": GOOD}, format="json"), NONE, 200)
        complete = self.draft(
            [*zip(NAMES, (True, True, True)), ("Retired", False)], self.establishment())
        self.saved(self.client.patch(self.detail(complete.pk), {
            "is_draft": False, "status_after_inspection": NONE}, format="json"), GOOD, 200)

    def test_a_requirement_added_after_the_draft_counts_as_unchecked(self):
        draft = self.draft(zip(NAMES, (True, True, True)))
        self.requirement("Delta")
        self.saved(self.client.patch(self.detail(draft.pk), {
            "is_draft": False, "status_after_inspection": GOOD}, format="json"), SOME, 200)

    def test_repeats_pair_in_saved_order(self):
        self.requirement(" Alpha ")
        names = ("Alpha", "Alpha", "Bravo", "Charlie")
        for ticks, expected in (((True, False, True, True), SOME), ((True, True, True, True), GOOD)):
            with self.subTest(ticks=ticks):
                body = self.body(self.items(ticks, names), self.establishment(), NONE)
                self.saved(self.client.post(WEB, body, format="json"), expected)

    def test_optional_requirements_count(self):
        SanitaryRequirement.objects.filter(pk=self.requirements[2].pk).update(is_required=False)
        body = self.body(self.items((True, True, False)), status=GOOD)
        self.saved(self.client.post(WEB, body, format="json"), SOME)

    def test_only_the_establishments_size_counts(self):
        self.requirement("Large only", size="large")
        self.saved(self.client.post(WEB, self.body(self.items((True, True, True))), format="json"), GOOD)

    def test_the_prefill_submitted_unchanged_keeps_its_meaning(self):
        first, _ = self.send(WEB, (True, False, True))
        self.saved(first, SOME)
        state = self.client.get(
            f"/api/sanitation/establishments/{self.record.pk}/requirement-state/").json()
        items = [{"requirement_name": r["name"], "is_complied": r["is_complied"]}
                 for r in state["requirements"]]
        self.saved(self.client.post(WEB, self.body(items), format="json"), SOME)

    def test_the_label_is_unchanged_until_b4e(self):
        response, _ = self.send(WEB, (False, False, False))
        self.assertEqual(self.saved(response, NONE)["status_after_inspection_label"], "Violation")

    def test_at_least_one_row_is_still_required(self):
        response = self.client.post(WEB, self.body([]), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Record at least one", str(response.json().get("checklist_items")))

    def test_a_zero_requirement_type_gets_its_code_without_a_status(self):
        record = self.establishment(SanitaryBusinessType.objects.create(name="Synthetic empty type"))
        response = self.client.post(WEB, self.body([], record), format="json")
        self.assertEqual((response.status_code, response.json().get("code")),
                         (400, "no_requirements_configured"))

    def test_legacy_results_stay_untouched(self):
        legacy = [SanitaryInspection.objects.create(
            establishment=self.record, inspector_name="Legacy", inspection_date="2026-01-01",
            status_after_inspection=value) for value in ("upcoming", "no_permit")]
        before = list(SanitaryInspection.objects.filter(pk__in=[i.pk for i in legacy]).values())
        response, _ = self.send(WEB, (True, False, False), status="upcoming")
        self.saved(response, SOME)
        self.assertEqual(
            list(SanitaryInspection.objects.filter(pk__in=[i.pk for i in legacy]).values()), before)

    def test_a_finalized_status_cannot_be_recomputed(self):
        final = SanitaryInspection.objects.create(
            establishment=self.record, inspector_name="Legacy", inspection_date="2026-01-01",
            status_after_inspection="upcoming")
        response = self.client.patch(self.detail(final.pk), {"status_after_inspection": GOOD}, format="json")
        self.assertEqual(response.status_code, 409)
        final.refresh_from_db()
        self.assertEqual(final.status_after_inspection, "upcoming")


class DraftStatusTests(Fixture):
    def test_draft_create_stores_the_provisional_status(self):
        for path in (WEB, MOBILE):
            for ticks, expected in CASES:
                with self.subTest(path=path, ticks=ticks):
                    body = self.body(self.items(ticks), self.establishment(), is_draft=True)
                    self.saved(self.client.post(path, body, format="json"), expected)

    def test_an_empty_draft_is_not_good_standing(self):
        self.saved(self.client.post(WEB, self.body([], is_draft=True), format="json"), NONE)

    def test_a_manual_draft_status_is_ignored(self):
        body = self.body(self.items((True, False, False)), status=GOOD, is_draft=True)
        created = self.saved(self.client.post(WEB, body, format="json"), SOME)
        self.saved(self.client.patch(
            self.detail(created["id"]), {"status_after_inspection": NONE}, format="json"), SOME, 200)

    def test_editing_ticks_updates_it(self):
        draft = self.draft(zip(NAMES, (False, False, False)))
        for method, ticks, expected in (("patch", (True, False, False), SOME),
                                        ("put", (True, True, True), GOOD),
                                        ("patch", (False, False, False), NONE)):
            with self.subTest(method=method, ticks=ticks):
                rows = [{"id": row.pk, "requirement_name": row.requirement_name, "is_complied": tick}
                        for row, tick in zip(draft.checklist_items.order_by("id"), ticks)]
                body = self.body(rows, is_draft=True)
                self.saved(getattr(self.client, method)(
                    self.detail(draft.pk), body, format="json"), expected, 200)

    def test_an_item_sent_without_a_tick_keeps_the_saved_tick(self):
        draft = self.draft(zip(NAMES, (True, True, False)))
        rows = [{"id": row.pk, "requirement_name": row.requirement_name, "notes": "Note"}
                for row in draft.checklist_items.order_by("id")]
        self.saved(self.client.patch(
            self.detail(draft.pk), {"checklist_items": rows}, format="json"), SOME, 200)

    def test_a_metadata_edit_corrects_a_stale_status(self):
        draft = self.draft(zip(NAMES, (True, False, False)))
        self.saved(self.client.patch(
            self.detail(draft.pk), {"remarks": "Edited"}, format="json"), SOME, 200)

    def test_a_metadata_edit_follows_todays_catalogue(self):
        draft = self.draft(zip(NAMES, (True, True, True)))
        self.requirement("Delta")
        self.saved(self.client.patch(
            self.detail(draft.pk), {"remarks": "Edited"}, format="json"), SOME, 200)

    def test_moving_a_draft_uses_the_new_catalogue(self):
        other = SanitaryBusinessType.objects.create(name="Synthetic other type")
        self.requirement("Alpha", kind=other)
        self.requirement("Delta", kind=other)
        draft = self.draft([("Alpha", True)])
        self.saved(self.client.patch(self.detail(draft.pk), {
            "establishment": self.establishment(other).pk}, format="json"), SOME, 200)

    def test_zero_requirement_drafts_are_for_completion(self):
        record = self.establishment(SanitaryBusinessType.objects.create(name="Synthetic empty type"))
        for path in (WEB, MOBILE):
            with self.subTest(path=path):
                body = self.body([], record, GOOD, is_draft=True)
                self.saved(self.client.post(path, body, format="json"), SOME)
        draft = self.draft([("Retired", True)], record)
        self.saved(self.client.patch(
            self.detail(draft.pk), {"remarks": "Edited"}, format="json"), SOME, 200)

    def test_drafts_never_sync_and_never_notify(self):
        before = SanitaryEstablishment.objects.values().get(pk=self.record.pk)
        with patch("api.services.notifications.notify_violation") as notify:
            body = self.body(self.items((False, False, False)), is_draft=True)
            created = self.saved(self.client.post(WEB, body, format="json"), NONE)
            self.saved(self.client.patch(
                self.detail(created["id"]), {"remarks": "Edited"}, format="json"), NONE, 200)
        notify.assert_not_called()
        self.assertEqual(SanitaryEstablishment.objects.values().get(pk=self.record.pk), before)


class SyncAndNotificationTests(Fixture):
    def state(self, record):
        record.refresh_from_db()
        return record.compliance_status, record.permit_status

    def test_the_sync_gets_the_computed_status(self):
        for path in (WEB, MOBILE, "draft finalization"):
            for ticks, expected, permit in (((True, True, True), GOOD, "renewal_due"),
                                            ((True, False, False), SOME, "renewal_due"),
                                            ((False, False, False), NONE, "renewal_due")):
                with self.subTest(path=path, ticks=ticks):
                    record = self.establishment()
                    response, code = self.send(path, ticks, record, status="upcoming")
                    self.saved(response, expected, code)
                    # B4d: the inspection leaves the permit as it was.
                    self.assertEqual(self.state(record), (expected, permit))

    def test_an_enforcement_suspension_is_preserved(self):
        record = self.establishment(enforcement_stage="suspension", permit_status="suspended")
        response, _ = self.send(WEB, (True, True, True), record, status=NONE)
        self.saved(response, GOOD)
        self.assertEqual(self.state(record), (GOOD, "suspended"))

    def test_only_the_current_inspection_syncs(self):
        newer, _ = self.send(WEB, (True, True, True), inspection_date="2026-03-20", status=SOME)
        self.saved(newer, GOOD)
        with patch("api.services.notifications.notify_violation") as notify:
            older, _ = self.send(WEB, (False, False, False), inspection_date="2026-03-01", status=GOOD)
            self.assertEqual(older.status_code, 400)
            self.assertEqual(older.data['code'], 'older_than_current')
        notify.assert_not_called()
        self.assertEqual(self.state(self.record), (GOOD, "renewal_due"))

    def test_notifies_only_for_a_computed_violation(self):
        for path in (WEB, MOBILE, "draft finalization"):
            for ticks, sent, calls in (((False, False, False), GOOD, 1), ((True, False, False), NONE, 0),
                                       ((True, True, True), NONE, 0)):
                with self.subTest(path=path, ticks=ticks):
                    with patch("api.services.notifications.notify_violation") as notify:
                        response, code = self.send(path, ticks, self.establishment(), status=sent)
                    self.assertEqual(response.status_code, code)
                    self.assertEqual(notify.call_count, calls)

    def test_alerts_only_when_it_becomes_a_violation(self):
        # One alert per violation: the admin only (N1: management, never the acting inspector).
        for day, ticks, total in (("10", (False, False, False), 1), ("11", (False, False, False), 1),
                                  ("12", (True, False, False), 1), ("13", (False, False, False), 2)):
            response, _ = self.send(WEB, ticks, inspection_date=f"2026-03-{day}")
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(
                Notification.objects.filter(notification_type="violation_alert").count(), total)


class CatalogueReadTests(Fixture):
    @staticmethod
    def catalogue_reads(queries):
        return [q["sql"] for q in queries.captured_queries if '"api_sanitaryrequirement"' in q["sql"]]

    def test_one_catalogue_read_on_every_path(self):
        draft = self.draft(zip(NAMES, (True, False, False)))
        requests = (
            ("web create", lambda: self.client.post(WEB, self.body(self.items((True, False, False))), format="json")),
            ("mobile create", lambda: self.client.post(MOBILE, self.body(self.items((True, False, False))), format="json")),
            ("draft create", lambda: self.client.post(
                WEB, self.body(self.items((True, False, False)), is_draft=True), format="json")),
            ("draft edit", lambda: self.client.patch(self.detail(draft.pk), {"remarks": "Edit"}, format="json")),
            ("finalization", lambda: self.client.patch(self.detail(draft.pk), {"is_draft": False}, format="json")),
        )
        for label, request in requests:
            with self.subTest(path=label):
                with CaptureQueriesContext(connection) as queries:
                    response = request()
                self.assertIn(response.status_code, (200, 201))
                self.assertEqual(response.data["status_after_inspection"], SOME)
                self.assertEqual(len(self.catalogue_reads(queries)), 1)

    def test_a_photo_adds_only_an_existence_gate_before_the_upload(self):
        photo = SimpleUploadedFile("inspection.jpg", b"\xff\xd8\xff synthetic", "image/jpeg")
        with patch("api.views.mobile.save_image_file", return_value="synthetic.jpg"), \
                CaptureQueriesContext(connection) as queries:
            response = self.client.post(MOBILE, {
                "establishment": self.record.pk, "inspection_date": "2026-03-10", "photo": photo,
                "checklist_items[0]requirement_name": "Alpha", "checklist_items[0]is_complied": "true",
            }, format="multipart")
        self.saved(response, SOME)
        reads = self.catalogue_reads(queries)
        # B5 reads IDs/names/is_required together for its catalogue snapshot.
        # Still exactly one full catalogue read plus the pre-upload EXISTS.
        self.assertEqual(sum('."requirement_name"' in sql for sql in reads), 1)
        self.assertEqual(len(reads), 2)

    def test_the_status_uses_the_list_that_was_validated(self):
        added = []

        def add_during_the_write(execute, sql, params, many, context):
            if not added and str(sql).startswith('INSERT INTO "api_sanitaryinspection" '):
                added.append(True)
                self.requirement("Added during the request")
            return execute(sql, params, many, context)

        with connection.execute_wrapper(add_during_the_write):
            response = self.client.post(WEB, self.body(self.items((True, True, True))), format="json")
        self.assertTrue(added)
        self.saved(response, GOOD)

    def test_reads_do_not_grow_with_the_checklist(self):
        def selects(size):
            kind = SanitaryBusinessType.objects.create(name=f"Synthetic size {size}")
            names = [f"Item {index}" for index in range(size)]
            for name in names:
                self.requirement(name, kind=kind)
            body = self.body(self.items([index > 0 for index in range(size)], names),
                             self.establishment(kind))
            with CaptureQueriesContext(connection) as queries:
                self.saved(self.client.post(WEB, body, format="json"), SOME)
            return sum(q["sql"].startswith("SELECT") for q in queries.captured_queries)

        self.assertEqual(selects(3), selects(40))
