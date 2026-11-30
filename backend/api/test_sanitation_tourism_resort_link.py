"""Phase 3: explicit staff link/unlink between a Tourism resort and a Sanitation establishment.

Run isolated, from backend:
    venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_tourism_resort_link
"""
import json
import threading
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection
from django.test import LiveServerTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    ActivityLog, Resort, SanitaryBusinessType, SanitaryComplaint, SanitaryEstablishment,
    SanitaryInspection, SanitaryInspectionChecklistItem, SanitaryPermitRenewal, UserProfile,
)

LIST = "/api/sanitation/tourism-resorts/"
LIST_KEYS = {"resort_id", "resort_name", "type", "location", "is_active", "sanitation_establishment"}
SUMMARY_KEYS = {"id", "business_name", "compliance_status", "permit_status", "linked_at",
                "is_archived"}  # 0087: additive archive flag (owner-approved addition)
LINK_FIELDS = ("tourism_resort", "tourism_linked_by", "tourism_linked_at")


def link_url(resort_id):
    return f"/api/sanitation/tourism-resorts/{resort_id}/link/"


def unlink_url(resort_id):
    return f"/api/sanitation/tourism-resorts/{resort_id}/unlink/"


def make_resort(resort_id, name, **extra):
    data = dict(resort_id=resort_id, resort_name=name, type="Beach Resort", location="Synthetic",
                short_description="Synthetic", access="Land", latitude=14.19, longitude=121.73,
                with_mayors_permit=True)
    data.update(extra)
    return Resort.objects.create(**data)


class Fixture:
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(name="Resort / Picnic Ground")
        self.staff = self.account("sanitation", "synthetic_link_staff")
        self.est_a = self.establishment("Synthetic Alpha Est", compliance_status="violation",
                                        permit_status="suspended", enforcement_stage="suspension")
        self.est_b = self.establishment("Synthetic Bravo Est")
        self.resort_a = make_resort(701, "Synthetic Alpha Resort")
        self.resort_b = make_resort(702, "Synthetic Bravo Resort")
        self.inactive = make_resort(703, "Synthetic Inactive Resort", is_active=False)
        self.placeholder = make_resort(704, "Synthetic Placeholder", is_placeholder=True)
        self.fallback = make_resort(705, "Synthetic Fallback", is_placeholder=True, is_fallback=True,
                                    is_active=False)
        inspection = SanitaryInspection.objects.create(
            establishment=self.est_a, inspector_name="Synthetic inspector", inspection_date="2026-11-01",
            status_after_inspection="violation", findings="Recorded finding")
        SanitaryInspectionChecklistItem.objects.create(inspection=inspection, requirement_name="Legacy",
                                                       is_complied=False, notes="keep")
        SanitaryPermitRenewal.objects.create(renewal_id="synthetic-renewal-1", establishment=self.est_a,
                                             permit_number="P-1", expiration_date="2026-12-31",
                                             submitted_requirements=["Legacy"])
        SanitaryComplaint.objects.create(complaint_id="synthetic-complaint-1", establishment=self.est_a,
                                         category="Synthetic", barangay="Abo-abo", reported_date="2026-11-02",
                                         description="Synthetic complaint")

    def account(self, role, username=None):
        user = User.objects.create_user(username or f"synthetic_{role}_link_user")
        if role is not None:
            UserProfile.objects.create(user=user, role=role)
        return user

    def establishment(self, name, **extra):
        data = dict(business_name=name, owner_name="Synthetic owner", business_type=self.kind,
                    permit_size="large", barangay="Abo-abo", address="Synthetic address")
        data.update(extra)
        return SanitaryEstablishment.objects.create(**data)

    def client_for(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.get_or_create(user=user)[0].key)
        return client

    def link_fields(self, establishment):
        return SanitaryEstablishment.objects.filter(pk=establishment.pk).values(*LINK_FIELDS).get()


@override_settings(USE_SEED_DATA=False)
class TourismResortLinkTests(Fixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client = self.client_for(self.staff)

    def link(self, resort, establishment, client=None, **body):
        payload = {"establishment_id": establishment.pk, "confirm": True, **body}
        return (client or self.client).post(link_url(resort.pk), payload, format="json")

    def unlink(self, resort, client=None, **body):
        return (client or self.client).post(unlink_url(resort.pk), {"confirm": True, **body}, format="json")

    # ---- access -------------------------------------------------------------
    def test_role_matrix_and_methods(self):
        for role in ("sanitation", "admin"):
            client = self.client_for(self.account(role, f"synthetic_ok_{role}"))
            self.assertEqual(self.link(self.resort_a, self.est_a, client).status_code, 200, role)
            self.assertEqual(self.unlink(self.resort_a, client).status_code, 200, role)
        for role in ("tourism", "tourist", "resort", "establishment", None):
            client = self.client_for(self.account(role, f"synthetic_denied_{role}"))
            self.assertEqual(self.link(self.resort_a, self.est_a, client).status_code, 403, role)
            self.assertEqual(self.unlink(self.resort_a, client).status_code, 403, role)
        self.assertEqual(self.link(self.resort_a, self.est_a, APIClient()).status_code, 401)
        self.assertEqual(self.unlink(self.resort_a, APIClient()).status_code, 401)
        for url in (link_url(701), unlink_url(701)):
            for method in ("get", "put", "patch", "delete"):
                self.assertEqual(getattr(self.client, method)(url).status_code, 405, (url, method))
        self.assertIsNone(self.link_fields(self.est_a)["tourism_resort"])

    # ---- validation ---------------------------------------------------------
    def test_confirm_must_be_literally_true(self):
        for confirm in (None, False, "true", 1, "yes", [True]):
            body = {"establishment_id": self.est_a.pk}
            if confirm is not None:
                body["confirm"] = confirm
            response = self.client.post(link_url(701), body, format="json")
            self.assertEqual(response.status_code, 400, confirm)
            self.assertIn("confirm", json.dumps(response.data).lower())
            unlinked = self.client.post(unlink_url(701), {} if confirm is None else {"confirm": confirm},
                                        format="json")
            self.assertEqual(unlinked.status_code, 400, confirm)
        for bad in (None, "abc", True, 0, -3):
            body = {"confirm": True} if bad is None else {"confirm": True, "establishment_id": bad}
            self.assertEqual(self.client.post(link_url(701), body, format="json").status_code, 400, bad)
        self.assertIsNone(self.link_fields(self.est_a)["tourism_resort"])
        self.assertFalse(ActivityLog.objects.exists())

    def test_unknown_and_hidden_targets_are_404_and_inactive_real_resort_may_be_linked(self):
        self.assertEqual(self.client.post(link_url(999), {"establishment_id": self.est_a.pk, "confirm": True},
                                          format="json").status_code, 404)
        self.assertEqual(self.client.post(link_url(701), {"establishment_id": 99999, "confirm": True},
                                          format="json").status_code, 404)
        for hidden in (self.placeholder, self.fallback):
            self.assertEqual(self.link(hidden, self.est_a).status_code, 404)
            self.assertEqual(self.unlink(hidden).status_code, 404)
        self.assertEqual(self.unlink(Resort(resort_id=999)).status_code, 404)
        self.assertIsNone(self.link_fields(self.est_a)["tourism_resort"])
        response = self.link(self.inactive, self.est_b)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.link_fields(self.est_b)["tourism_resort"], 703)

    # ---- conflicts ----------------------------------------------------------
    def test_conflicts_are_409_with_minimal_detail(self):
        self.assertEqual(self.link(self.resort_a, self.est_a).status_code, 200)
        cases = (
            (self.resort_a, self.est_b, "resort_already_linked"),
            (self.resort_b, self.est_a, "establishment_already_linked"),
            (self.resort_a, self.est_a, "already_linked"),
        )
        for resort, establishment, code in cases:
            response = self.link(resort, establishment)
            self.assertEqual(response.status_code, 409, code)
            self.assertEqual(response.data["code"], code)
            text = json.dumps(response.data)
            for leak in ("owner", "user", "linked_by", "permit", "compliance", "Synthetic owner", "staff"):
                self.assertNotIn(leak, text, (code, leak))
        detail = self.link(self.resort_a, self.est_b).data
        self.assertEqual(detail["establishment"], {"id": self.est_a.pk, "business_name": "Synthetic Alpha Est"})
        detail = self.link(self.resort_b, self.est_a).data
        self.assertEqual(detail["resort"], {"resort_id": 701, "resort_name": "Synthetic Alpha Resort"})
        self.assertEqual(self.link_fields(self.est_b)["tourism_resort"], None)
        self.assertEqual(ActivityLog.objects.count(), 1)

    # ---- success + integrity -----------------------------------------------
    def snapshot(self):
        counts = {model._meta.label: model.objects.count() for model in apps.get_models()}
        rows = {}
        for model in (SanitaryEstablishment, SanitaryInspection, SanitaryInspectionChecklistItem,
                      SanitaryPermitRenewal, SanitaryComplaint, Resort, SanitaryBusinessType):
            fields = [f.attname for f in model._meta.concrete_fields if f.name not in LINK_FIELDS]
            rows[model._meta.label] = list(model.objects.order_by("pk").values_list(*fields))
        return counts, rows

    def test_link_and_unlink_change_nothing_else_and_are_audited(self):
        before_counts, before_rows = self.snapshot()
        response = self.link(self.resort_a, self.est_a)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"resort_id", "sanitation_establishment"})
        summary = response.data["sanitation_establishment"]
        self.assertEqual(set(summary), SUMMARY_KEYS)
        self.assertEqual((summary["id"], summary["business_name"], summary["compliance_status"],
                          summary["permit_status"]), (self.est_a.pk, "Synthetic Alpha Est", "violation", "suspended"))
        stored = SanitaryEstablishment.objects.get(pk=self.est_a.pk)
        self.assertEqual((stored.tourism_resort_id, stored.tourism_linked_by_id), (701, self.staff.pk))
        self.assertIsNotNone(stored.tourism_linked_at)
        after_counts, after_rows = self.snapshot()
        self.assertEqual(after_rows, before_rows)  # incl. updated_at, enforcement, permit, compliance
        changed = {k: (before_counts[k], after_counts[k]) for k in before_counts if before_counts[k] != after_counts[k]}
        self.assertEqual(changed, {"api.ActivityLog": (0, 1)})
        entry = ActivityLog.objects.get()
        self.assertEqual((entry.user_id, entry.module, entry.action, entry.record_type, entry.record_id),
                         (self.staff.pk, "sanitation", "update", "SanitaryEstablishment", str(self.est_a.pk)))
        self.assertIn("#701", entry.record_label)
        self.assertIn(f"#{self.est_a.pk}", entry.record_label)
        self.assertIn("link", entry.record_label.lower())

        response = self.unlink(self.resort_a)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"resort_id": 701, "sanitation_establishment": None})
        self.assertEqual(self.link_fields(self.est_a),
                         {"tourism_resort": None, "tourism_linked_by": None, "tourism_linked_at": None})
        final_counts, final_rows = self.snapshot()
        self.assertEqual(final_rows, before_rows)
        changed = {k: (before_counts[k], final_counts[k]) for k in before_counts if before_counts[k] != final_counts[k]}
        self.assertEqual(changed, {"api.ActivityLog": (0, 2)})
        last = ActivityLog.objects.order_by("-id").first()
        self.assertEqual((last.user_id, last.record_id), (self.staff.pk, str(self.est_a.pk)))
        self.assertIn("unlink", last.record_label.lower())
        self.assertIn("#701", last.record_label)
        # Re-link after unlink works, to another establishment too.
        self.assertEqual(self.link(self.resort_a, self.est_b).status_code, 200)

    def test_unlink_requires_an_existing_link(self):
        response = self.unlink(self.resort_a)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "not_linked")
        self.assertFalse(ActivityLog.objects.exists())

    # ---- race backstops (deterministic) -------------------------------------
    def test_db_unique_constraint_backstop_returns_409(self):
        from api.views import sanitation_tourism_resorts as views
        self.assertEqual(self.link(self.resort_a, self.est_a).status_code, 200)
        # Pre-check passes (patched), but a conflicting link is already committed.
        with patch.object(views, "link_conflict", return_value=None):
            response = self.link(self.resort_a, self.est_b)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "resort_already_linked")
        self.assertIsNone(self.link_fields(self.est_b)["tourism_resort"])
        with patch.object(views, "link_conflict", return_value=None):
            response = self.link(self.resort_b, self.est_a)  # establishment holds resort A
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "establishment_already_linked")
        self.assertEqual(self.link_fields(self.est_a)["tourism_resort"], 701)
        self.assertEqual(ActivityLog.objects.count(), 1)

    def test_conflict_inserted_between_check_and_write_returns_409(self):
        from api.views import sanitation_tourism_resorts as views
        original = views.link_conflict

        def racing_check(resort, establishment):
            result = original(resort, establishment)
            # Another request commits a link to the same resort right after our check.
            SanitaryEstablishment.objects.filter(pk=self.est_b.pk).update(tourism_resort=resort)
            return result

        with patch.object(views, "link_conflict", side_effect=racing_check):
            response = self.link(self.resort_a, self.est_a)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "resort_already_linked")
        # The whole request rolled back, including the racing write made inside it.
        self.assertIsNone(self.link_fields(self.est_a)["tourism_resort"])
        self.assertFalse(ActivityLog.objects.exists())

    # ---- list summary --------------------------------------------------------
    def test_list_summary_shapes_and_query_count(self):
        self.link(self.resort_a, self.est_a)
        self.link(self.inactive, self.est_b)
        for index in range(10):
            make_resort(800 + index, f"Synthetic Extra {index:02d}")
        with CaptureQueriesContext(connection) as queries:
            rows = self.client.get(LIST, {"include_inactive": "true"}).data
        list_queries = [q["sql"] for q in queries.captured_queries if "api_resort" in q["sql"].lower()]
        self.assertEqual(len(list_queries), 1, list_queries)
        joined = " ".join(q["sql"].lower() for q in queries.captured_queries)
        for table in ("touristrecord", "feedback", "monthlyarrival"):
            self.assertNotIn(table, joined)
        by_id = {row["resort_id"]: row for row in rows}
        self.assertNotIn(704, by_id)
        self.assertNotIn(705, by_id)
        for row in rows:
            self.assertEqual(set(row), LIST_KEYS)
        self.assertIsNone(by_id[702]["sanitation_establishment"])
        linked = by_id[701]["sanitation_establishment"]
        self.assertEqual(set(linked), SUMMARY_KEYS)
        self.assertEqual((linked["id"], linked["business_name"], linked["compliance_status"],
                          linked["permit_status"]), (self.est_a.pk, "Synthetic Alpha Est", "violation", "suspended"))
        self.assertIsNotNone(linked["linked_at"])
        self.assertEqual(by_id[703]["sanitation_establishment"]["id"], self.est_b.pk)
        default_ids = [row["resort_id"] for row in self.client.get(LIST).data]
        self.assertNotIn(703, default_ids)
        self.assertIn(701, default_ids)
        text = json.dumps(rows)
        for leak in ("linked_by", "owner", "with_mayors_permit", "tourism_rating", "user"):
            self.assertNotIn(leak, text)


@override_settings(USE_SEED_DATA=False)
class TourismResortLinkHTTPTests(Fixture, LiveServerTestCase):
    host = "127.0.0.1"

    def http(self, path, body=None, token=None):
        # Client threads must not touch the database (their connections would stay open).
        token = token or Token.objects.get_or_create(user=self.staff)[0].key
        request = Request(self.live_server_url + path, method="POST" if body is not None else "GET",
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={"Content-Type": "application/json", "Authorization": "Token " + token})
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def summary_for(self, resort_id):
        status, rows = self.http(LIST)
        self.assertEqual(status, 200)
        return next(row for row in rows if row["resort_id"] == resort_id)["sanitation_establishment"]

    def test_real_http_link_list_unlink_list(self):
        self.assertIsNone(self.summary_for(701))
        status, body = self.http(link_url(701), {"establishment_id": self.est_a.pk, "confirm": True})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.summary_for(701)["id"], self.est_a.pk)
        status, body = self.http(unlink_url(701), {"confirm": True})
        self.assertEqual((status, body), (200, {"resort_id": 701, "sanitation_establishment": None}))
        self.assertIsNone(self.summary_for(701))

    def race(self, bodies):
        token = Token.objects.get_or_create(user=self.staff)[0].key  # before the threads start
        barrier = threading.Barrier(len(bodies))
        results = [None] * len(bodies)

        def run(index, path, body):
            barrier.wait()
            results[index] = self.http(path, body, token=token)

        threads = [threading.Thread(target=run, args=(i, path, body)) for i, (path, body) in enumerate(bodies)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        return results

    def test_real_concurrent_requests_never_double_link_or_500(self):
        for round_ in range(5):
            SanitaryEstablishment.objects.update(tourism_resort=None, tourism_linked_by=None, tourism_linked_at=None)
            # Same resort, two establishments.
            results = self.race([(link_url(701), {"establishment_id": self.est_a.pk, "confirm": True}),
                                 (link_url(701), {"establishment_id": self.est_b.pk, "confirm": True})])
            self.assertEqual(sorted(status for status, _ in results), [200, 409], (round_, results))
            self.assertEqual(SanitaryEstablishment.objects.filter(tourism_resort=701).count(), 1)
            SanitaryEstablishment.objects.update(tourism_resort=None, tourism_linked_by=None, tourism_linked_at=None)
            # Same establishment, two resorts.
            results = self.race([(link_url(701), {"establishment_id": self.est_a.pk, "confirm": True}),
                                 (link_url(702), {"establishment_id": self.est_a.pk, "confirm": True})])
            self.assertEqual(sorted(status for status, _ in results), [200, 409], (round_, results))
            self.assertEqual(SanitaryEstablishment.objects.filter(tourism_resort__isnull=False).count(), 1)
