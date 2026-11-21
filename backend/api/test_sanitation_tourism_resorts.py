"""Sanitation's read-only view of Tourism resorts (Phase 1: no link, no writes).

Run isolated, from backend:
    venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_tourism_resorts
"""
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.contrib.auth.models import User
from django.db import connection
from django.test import LiveServerTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    Resort, SanitaryBusinessType, SanitaryEstablishment, TouristRecord, UserProfile,
)

URL = "/api/sanitation/tourism-resorts/"
# Phase 3 added the linked-establishment summary (null when not linked).
ALLOWED_KEYS = {"resort_id", "resort_name", "type", "location", "is_active", "sanitation_establishment"}
FORBIDDEN_KEYS = {
    "user", "images", "image_key", "with_mayors_permit", "tourism_rating", "monthly_arrivals",
    "yearly_arrivals", "review_count", "itinerary_ids", "is_placeholder", "is_fallback",
    "latitude", "longitude", "coordinates", "short_description", "access", "tourist_records",
}


def make_resort(resort_id, name, **extra):
    data = {
        "resort_id": resort_id, "resort_name": name, "type": "Beach Resort",
        "location": f"Synthetic location {resort_id}", "short_description": "Synthetic",
        "access": "Land", "latitude": 14.19, "longitude": 121.73,
        "with_mayors_permit": True, "image_key": "synthetic-key",
        "images": ["/media/synthetic.jpg"], "itinerary_ids": [1], "tourism_rating": 4.5,
        "monthly_arrivals": 99,
    }
    data.update(extra)
    return Resort.objects.create(**data)


class TourismResortFixture:
    def setUp(self):
        self.owner = User.objects.create_user("synthetic_resort_owner_account")
        self.active_b = make_resort(901, "Synthetic Bravo Cove", user=self.owner)
        self.active_a = make_resort(902, "Synthetic Alpha Beach", type="Camping Resort")
        self.inactive = make_resort(903, "Synthetic Charlie Inactive", is_active=False)
        self.placeholder = make_resort(904, "Synthetic Placeholder Import", is_placeholder=True)
        self.inactive_placeholder = make_resort(905, "Synthetic Placeholder Inactive",
                                                is_placeholder=True, is_active=False)
        self.fallback = make_resort(906, "Synthetic Fallback", type="Private Residence / Others",
                                    is_placeholder=True, is_fallback=True, is_active=False)
        # A fallback flag alone (without placeholder) must still be excluded.
        self.fallback_only = make_resort(907, "Synthetic Fallback Only", is_fallback=True)
        kind = SanitaryBusinessType.objects.create(name="Synthetic Resort Type")
        SanitaryEstablishment.objects.create(
            business_name="Synthetic Alpha Beach", owner_name="Synthetic owner",
            business_type=kind, permit_size="sp", barangay="Abo-abo", address="Synthetic")

    def user(self, role, username=None):
        account = User.objects.create_user(username or f"synthetic_{role}_viewer")
        if role is not None:
            UserProfile.objects.create(user=account, role=role)
        return account

    def client_for(self, role):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=self.user(role)).key)
        return client


@override_settings(USE_SEED_DATA=False)
class SanitationTourismResortTests(TourismResortFixture, TestCase):
    def test_role_matrix(self):
        for role in ("sanitation", "admin"):
            self.assertEqual(self.client_for(role).get(URL).status_code, 200, role)
        for role in ("tourism", "tourist", "establishment", "resort"):
            self.assertEqual(self.client_for(role).get(URL).status_code, 403, role)
        account = self.user(None, "synthetic_no_profile")
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=account).key)
        self.assertEqual(client.get(URL).status_code, 403)
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_default_lists_active_real_resorts_ordered_by_name_with_exact_keys(self):
        response = self.client_for("sanitation").get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, list)
        self.assertEqual([row["resort_id"] for row in response.data], [902, 901])
        for row in response.data:
            self.assertEqual(set(row), ALLOWED_KEYS)
            self.assertFalse(FORBIDDEN_KEYS & set(row))
        self.assertEqual(dict(response.data[0]), {
            "resort_id": 902, "resort_name": "Synthetic Alpha Beach", "type": "Camping Resort",
            "location": "Synthetic location 902", "is_active": True, "sanitation_establishment": None,
        })

    def test_include_inactive_toggle_never_returns_placeholder_or_fallback(self):
        client = self.client_for("sanitation")
        rows = client.get(URL, {"include_inactive": "true"}).data
        self.assertEqual([row["resort_id"] for row in rows], [902, 901, 903])
        self.assertEqual([row["is_active"] for row in rows], [True, True, False])
        for value in ("false", "", "yes-please", "0"):
            ids = [row["resort_id"] for row in client.get(URL, {"include_inactive": value}).data]
            self.assertEqual(ids, [902, 901], value)
        self.assertEqual([row["resort_id"] for row in client.get(URL, {"include_inactive": "TRUE"}).data],
                         [902, 901, 903])

    def test_write_methods_are_not_allowed_and_change_nothing(self):
        client = self.client_for("sanitation")
        before = (list(Resort.objects.order_by("pk").values()),
                  list(SanitaryEstablishment.objects.order_by("pk").values()))
        body = {"resort_id": 950, "resort_name": "Injected", "type": "x", "location": "x"}
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(client, method)(URL, body, format="json").status_code, 405, method)
        self.assertEqual(getattr(client, "get")(URL).status_code, 200)
        after = (list(Resort.objects.order_by("pk").values()),
                 list(SanitaryEstablishment.objects.order_by("pk").values()))
        self.assertEqual(before, after)

    def test_reads_only_resort_table_and_never_tourist_records(self):
        client = self.client_for("sanitation")
        with CaptureQueriesContext(connection) as queries:
            client.get(URL, {"include_inactive": "true"})
        sql = " ".join(query["sql"].lower() for query in queries.captured_queries)
        self.assertNotIn(TouristRecord._meta.db_table.lower(), sql)
        self.assertNotIn("feedback", sql)
        self.assertNotIn("monthlyarrival", sql)
        self.assertFalse([q for q in queries.captured_queries
                          if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
                          and "authtoken" not in q["sql"].lower()])

    @override_settings(USE_SEED_DATA=True)
    def test_listing_never_runs_reference_seeding(self):
        # The Tourism seeder can add and delete resorts; this read must not trigger it.
        before = Resort.objects.count(), SanitaryEstablishment.objects.count()
        self.assertEqual(self.client_for("sanitation").get(URL).status_code, 200)
        self.assertEqual((Resort.objects.count(), SanitaryEstablishment.objects.count()), before)


@override_settings(USE_SEED_DATA=False)
class SanitationTourismResortHTTPTests(TourismResortFixture, LiveServerTestCase):
    host = "127.0.0.1"

    def http(self, token, method="GET", query="", body=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Token " + token
        request = Request(self.live_server_url + URL + query, method=method, headers=headers,
                          data=json.dumps(body).encode() if body is not None else None)
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)

    def token(self, role):
        return Token.objects.create(user=self.user(role)).key

    def test_real_http_read_only_allowlisted_listing(self):
        counts = Resort.objects.count(), SanitaryEstablishment.objects.count()
        sanitation = self.token("sanitation")
        status, rows = self.http(sanitation)
        self.assertEqual(status, 200)
        self.assertEqual([row["resort_id"] for row in rows], [902, 901])
        self.assertTrue(all(set(row) == ALLOWED_KEYS for row in rows))
        status, rows = self.http(sanitation, query="?include_inactive=true")
        self.assertEqual((status, [row["resort_id"] for row in rows]), (200, [902, 901, 903]))
        self.assertEqual(self.http(self.token("tourism"))[0], 403)
        self.assertEqual(self.http(None)[0], 401)
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            self.assertEqual(self.http(sanitation, method=method, body={"resort_name": "x"})[0], 405)
        self.assertEqual((Resort.objects.count(), SanitaryEstablishment.objects.count()), counts)
