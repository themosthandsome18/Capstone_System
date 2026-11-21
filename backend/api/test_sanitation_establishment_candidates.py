"""Phase 4a: manual, read-only establishment search for the Tourism resort link picker.

Run isolated, from backend:
    venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_establishment_candidates
"""
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.contrib.auth.models import User
from django.db import connection
from django.test import LiveServerTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import ActivityLog, Resort, SanitaryBusinessType, SanitaryEstablishment, UserProfile

URL = "/api/sanitation/tourism-resorts/establishment-candidates/"
KEYS = {"id", "business_name", "business_type", "barangay", "permit_number", "permit_status",
        "compliance_status", "is_resort_type", "linked_resort"}


def make_resort(resort_id, name):
    return Resort.objects.create(resort_id=resort_id, resort_name=name, type="Beach Resort", location="Synthetic",
                                 short_description="Synthetic", access="Land", latitude=14.19, longitude=121.73)


class Fixture:
    def setUp(self):
        self.staff = self.account("sanitation", "synthetic_candidates_staff")
        # Migration 0080 already creates "Pool / Resort" in a fresh database.
        kinds = {name: SanitaryBusinessType.objects.get_or_create(name=name)[0]
                 for name in ("Resort / Picnic Ground", "Pool / Resort", "Drug Store")}
        self.owner_account = User.objects.create_user("synthetic_owner_account")

        def est(name, kind, permit, **extra):
            return SanitaryEstablishment.objects.create(
                business_name=name, owner_name="Secret Owner Name", business_type=kinds[kind],
                permit_size="large", barangay="Abo-abo", address="Secret Street 1", contact_number="09170000000",
                permit_number=permit, latitude=14.1, longitude=121.7, user=self.owner_account, **extra)

        self.beach = est("Synthetic BEACH Haven", "Resort / Picnic Ground", "SP-2026-001")
        self.pool = est("Synthetic beach pool", "Pool / Resort", "LG-2026-002", compliance_status="violation",
                        permit_status="suspended")
        self.drug = est("Synthetic Pharmacy", "Drug Store", "SP-2026-003")
        self.resort = make_resort(601, "Synthetic Linked Resort")
        SanitaryEstablishment.objects.filter(pk=self.pool.pk).update(tourism_resort=self.resort)

    def account(self, role, username):
        user = User.objects.create_user(username)
        if role is not None:
            UserProfile.objects.create(user=user, role=role)
        return user

    def client_for(self, user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.get_or_create(user=user)[0].key)
        return client


@override_settings(USE_SEED_DATA=False)
class EstablishmentCandidatesTests(Fixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client = self.client_for(self.staff)

    def search(self, **params):
        return self.client.get(URL, params)

    def test_role_matrix_and_methods(self):
        for role in ("sanitation", "admin"):
            self.assertEqual(self.client_for(self.account(role, f"ok_{role}")).get(URL, {"q": "be"}).status_code, 200)
        for role in ("tourism", "tourist", "resort", "establishment", None):
            client = self.client_for(self.account(role, f"denied_{role}"))
            self.assertEqual(client.get(URL, {"q": "be"}).status_code, 403, role)
        self.assertEqual(APIClient().get(URL, {"q": "be"}).status_code, 401)
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(URL, {"q": "be"}, format="json").status_code, 405)

    def test_query_must_have_at_least_two_characters(self):
        for params in ({}, {"q": ""}, {"q": "   "}, {"q": "b"}, {"q": "  b  "}):
            response = self.search(**params)
            self.assertEqual(response.status_code, 400, params)
            self.assertIn("2 characters", json.dumps(response.data))
        self.assertEqual(self.search(q=" be ").status_code, 200)

    def test_contains_match_on_name_and_permit_number_ordered(self):
        rows = self.search(q="beach").data
        self.assertEqual([row["business_name"] for row in rows], ["Synthetic BEACH Haven", "Synthetic beach pool"])
        self.assertEqual([row["id"] for row in self.search(q="2026-003").data], [self.drug.pk])
        self.assertEqual([row["id"] for row in self.search(q="sp-2026").data], [self.beach.pk, self.drug.pk])
        self.assertEqual(self.search(q="zzz").data, [])
        # Not a similarity search: neither owner name nor address nor type is searched.
        self.assertEqual(self.search(q="Secret").data, [])
        self.assertEqual(self.search(q="Drug Store").data, [])

    def test_exact_keys_values_and_no_private_data(self):
        rows = {row["id"]: row for row in self.search(q="synthetic").data}
        for row in rows.values():
            self.assertEqual(set(row), KEYS)
        self.assertEqual(rows[self.beach.pk], {
            "id": self.beach.pk, "business_name": "Synthetic BEACH Haven", "business_type": "Resort / Picnic Ground",
            "barangay": "Abo-abo", "permit_number": "SP-2026-001", "permit_status": "active",
            "compliance_status": "not_yet_inspected", "is_resort_type": True, "linked_resort": None,
        })
        self.assertTrue(rows[self.pool.pk]["is_resort_type"])
        self.assertEqual(rows[self.pool.pk]["linked_resort"], {"resort_id": 601, "resort_name": "Synthetic Linked Resort"})
        self.assertEqual((rows[self.pool.pk]["compliance_status"], rows[self.pool.pk]["permit_status"]),
                         ("violation", "suspended"))
        self.assertFalse(rows[self.drug.pk]["is_resort_type"])
        text = json.dumps(list(rows.values()))
        for private in ("Secret Owner Name", "Secret Street", "09170000000", "synthetic_owner_account",
                        "14.1", "121.7", "tracking", "owner", "user", "photo", "inspection", "renewal"):
            self.assertNotIn(private, text)

    def test_limit_default_max_and_validation(self):
        kind = SanitaryBusinessType.objects.get(name="Drug Store")
        for index in range(60):
            SanitaryEstablishment.objects.create(business_name=f"Bulk Store {index:02d}", owner_name="O",
                                                 business_type=kind, barangay="B", address="A")
        self.assertEqual(len(self.search(q="bulk").data), 20)
        self.assertEqual(len(self.search(q="bulk", limit="5").data), 5)
        self.assertEqual(len(self.search(q="bulk", limit="50").data), 50)
        self.assertEqual(len(self.search(q="bulk", limit="500").data), 50)
        names = [row["business_name"] for row in self.search(q="bulk", limit="3").data]
        self.assertEqual(names, ["Bulk Store 00", "Bulk Store 01", "Bulk Store 02"])
        for bad in ("0", "-1", "abc", "2.5", ""):
            self.assertEqual(self.search(q="bulk", limit=bad).status_code, 400, bad)

    def test_resort_parameters_are_ignored(self):
        baseline = self.search(q="synthetic").data
        for extra in ({"resort_id": 601}, {"resort_name": "Synthetic Linked Resort"},
                      {"resort_id": 601, "resort_name": "beach"}):
            self.assertEqual(self.search(q="synthetic", **extra).data, baseline, extra)

    def test_query_count_is_constant_and_nothing_is_written(self):
        kind = SanitaryBusinessType.objects.get(name="Pool / Resort")
        for index in range(8):
            created = SanitaryEstablishment.objects.create(business_name=f"Synthetic Extra {index}", owner_name="O",
                                                           business_type=kind, barangay="B", address="A")
            SanitaryEstablishment.objects.filter(pk=created.pk).update(
                tourism_resort=make_resort(610 + index, f"Extra resort {index}"))
        counts = (SanitaryEstablishment.objects.count(), Resort.objects.count(), ActivityLog.objects.count())
        with CaptureQueriesContext(connection) as small:
            self.search(q="synthetic b")
        with CaptureQueriesContext(connection) as large:
            rows = self.search(q="synthetic", limit="50").data
        self.assertEqual(len(rows), 11)
        self.assertEqual(len(large.captured_queries), len(small.captured_queries))
        writes = [q for q in large.captured_queries
                  if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
        self.assertEqual(writes, [])
        self.assertEqual((SanitaryEstablishment.objects.count(), Resort.objects.count(),
                          ActivityLog.objects.count()), counts)


@override_settings(USE_SEED_DATA=False)
class EstablishmentCandidatesHTTPTests(Fixture, LiveServerTestCase):
    host = "127.0.0.1"

    def http(self, path, params=None, body=None):
        token = Token.objects.get_or_create(user=self.staff)[0].key
        url = self.live_server_url + path + (("?" + urlencode(params)) if params else "")
        request = Request(url, method="POST" if body is not None else "GET",
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={"Content-Type": "application/json", "Authorization": "Token " + token})
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def test_real_http_search_by_name_and_permit_then_linked_flag(self):
        status, rows = self.http(URL, {"q": "pharm"})
        self.assertEqual((status, [row["id"] for row in rows]), (200, [self.drug.pk]))
        status, rows = self.http(URL, {"q": "SP-2026-001"})
        self.assertEqual((status, [row["id"] for row in rows]), (200, [self.beach.pk]))
        self.assertIsNone(rows[0]["linked_resort"])
        other = make_resort(602, "Synthetic Second Resort")
        status, _ = self.http(f"/api/sanitation/tourism-resorts/{other.pk}/link/",
                              body={"establishment_id": self.beach.pk, "confirm": True})
        self.assertEqual(status, 200)
        status, rows = self.http(URL, {"q": "SP-2026-001"})
        self.assertEqual(rows[0]["linked_resort"], {"resort_id": 602, "resort_name": "Synthetic Second Resort"})
