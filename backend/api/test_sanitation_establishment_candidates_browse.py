"""Phase 4b-3a: browse mode of the establishment candidates endpoint.

Without a search text (q absent, empty or whitespace only) the endpoint lists the
resort-type establishments that are not linked to any Tourism resort yet,
alphabetically (case-insensitive, then id). No ranking or similarity of any kind.
The response stays a bare list; the client detects another page by asking for
limit = page_size + 1.

Run isolated, from backend:
    venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_establishment_candidates_browse
"""
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.db import connection
from django.test import LiveServerTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import ActivityLog, Resort, SanitaryBusinessType, SanitaryEstablishment
from api.test_sanitation_establishment_candidates import KEYS, URL, Fixture, make_resort


class BrowseFixture(Fixture):
    def add(self, name, kind="Pool / Resort", linked_to=None):
        created = SanitaryEstablishment.objects.create(
            business_name=name, owner_name="Secret Owner Name", business_type=SanitaryBusinessType.objects.get(name=kind),
            barangay="Abo-abo", address="Secret Street 1", contact_number="09170000000")
        if linked_to is not None:
            SanitaryEstablishment.objects.filter(pk=created.pk).update(tourism_resort=linked_to)
        return created


@override_settings(USE_SEED_DATA=False)
class EstablishmentCandidatesBrowseTests(BrowseFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client = self.client_for(self.staff)

    def browse(self, **params):
        return self.client.get(URL, params)

    def test_browse_lists_only_unlinked_resort_types_case_insensitive_with_id_tie_break(self):
        first = self.add("alpha cove")
        second = self.add("Alpha Cove", kind="Resort / Picnic Ground")
        third = self.add("ALPHA cove")
        zeta = self.add("Zeta Springs", kind="Resort / Picnic Ground")
        bravo = self.add("bravo Bay")
        self.add("Aaa Linked Pool", linked_to=make_resort(620, "Synthetic Other Resort"))
        self.add("Aaa Drug Store", kind="Drug Store")
        response = self.browse()
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, list)
        self.assertEqual([row["id"] for row in response.data],
                         [first.pk, second.pk, third.pk, bravo.pk, self.beach.pk, zeta.pk])
        for row in response.data:
            self.assertEqual(set(row), KEYS)
            self.assertIsNone(row["linked_resort"])
            self.assertTrue(row["is_resort_type"])
        # The linked pool and the drug store from the shared fixture are excluded too.
        ids = {row["id"] for row in response.data}
        self.assertNotIn(self.pool.pk, ids)
        self.assertNotIn(self.drug.pk, ids)
        text = json.dumps(response.data)
        for private in ("Secret Owner Name", "Secret Street", "09170000000", "synthetic_owner_account",
                        "14.1", "121.7", "tracking", "owner", "user", "photo", "inspection", "renewal"):
            self.assertNotIn(private, text)

    def test_blank_q_is_browse_short_q_is_400_and_search_is_unchanged(self):
        baseline = self.browse().data
        self.assertEqual([row["id"] for row in baseline], [self.beach.pk])
        for params in ({"q": ""}, {"q": "   "}):
            response = self.browse(**params)
            self.assertEqual((response.status_code, response.data), (200, baseline), params)
        for params in ({"q": "b"}, {"q": "  b  "}):
            response = self.browse(**params)
            self.assertEqual(response.status_code, 400, params)
            self.assertIn("2 characters", json.dumps(response.data))
        # Search mode (2+ characters) still covers every business type and linked rows.
        rows = {row["id"]: row for row in self.browse(q="synthetic").data}
        self.assertEqual(set(rows), {self.beach.pk, self.pool.pk, self.drug.pk})
        self.assertFalse(rows[self.drug.pk]["is_resort_type"])
        self.assertEqual(rows[self.pool.pk]["linked_resort"], {"resort_id": 601, "resort_name": "Synthetic Linked Resort"})

    def test_page_size_plus_one_convention_disjoint_pages_and_end(self):
        for name in ("Synthetic Cove", "Synthetic Dunes", "Synthetic Estate", "Synthetic Falls"):
            self.add(name)
        everything = [row["business_name"] for row in self.browse().data]
        self.assertEqual(everything, ["Synthetic BEACH Haven", "Synthetic Cove", "Synthetic Dunes",
                                      "Synthetic Estate", "Synthetic Falls"])
        # A client with page size 3 asks for 4: getting 4 means another page exists.
        self.assertEqual(len(self.browse(limit="3").data), 3)
        self.assertEqual(len(self.browse(limit="4").data), 4)
        # Pages are disjoint and in alphabetical order.
        pages = [[row["business_name"] for row in self.browse(limit="2", offset=str(offset)).data]
                 for offset in (0, 2, 4)]
        self.assertEqual(pages, [everything[0:2], everything[2:4], everything[4:5]])
        # The last page returns fewer rows than asked; past the end is empty.
        self.assertEqual(len(self.browse(limit="3", offset="3").data), 2)
        self.assertEqual(self.browse(offset="5").data, [])
        self.assertEqual(self.browse(offset="500").data, [])
        # limit = 20 + 1 works under the cap of 50.
        for index in range(20):
            self.add(f"Synthetic Zz Bulk {index:02d}")
        self.assertEqual(len(self.browse(limit="21").data), 21)
        self.assertEqual(len(self.browse(limit="21", offset="21").data), 4)
        self.assertEqual(len(self.browse().data), 20)
        self.assertEqual(len(self.browse(limit="500").data), 25)

    def test_offset_validation_and_search_mode_offset(self):
        for bad in ("-1", "abc", "2.5", ""):
            response = self.browse(offset=bad)
            self.assertEqual(response.status_code, 400, bad)
            self.assertIn("offset", response.data)
            self.assertEqual(self.browse(q="synthetic", offset=bad).status_code, 400, bad)
        for bad in ("0", "-1", "abc", "2.5", ""):
            self.assertEqual(self.browse(limit=bad).status_code, 400, bad)
        self.assertEqual(self.browse(offset="0").data, self.browse().data)
        searched = self.browse(q="synthetic").data
        self.assertEqual(self.browse(q="synthetic", offset="0").data, searched)
        self.assertEqual(self.browse(q="synthetic", offset="1").data, searched[1:])

    def test_resort_parameters_are_ignored_in_browse(self):
        baseline = self.browse().data
        self.assertEqual([row["id"] for row in baseline], [self.beach.pk])
        for extra in ({"resort_id": 601}, {"resort_name": "Synthetic Linked Resort"},
                      {"resort_id": 601, "resort_name": "beach"}):
            self.assertEqual(self.browse(**extra).data, baseline, extra)

    def test_role_matrix_in_browse(self):
        for role in ("sanitation", "admin"):
            self.assertEqual(self.client_for(self.account(role, f"ok_{role}")).get(URL).status_code, 200)
        for role in ("tourism", "tourist", "resort", "establishment", None):
            client = self.client_for(self.account(role, f"denied_{role}"))
            self.assertEqual(client.get(URL).status_code, 403, role)
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_browse_query_count_is_bounded_limit_in_sql_and_nothing_is_written(self):
        with CaptureQueriesContext(connection) as small:
            self.assertEqual(len(self.browse().data), 1)
        for index in range(30):
            self.add(f"Synthetic Many {index:02d}", kind="Resort / Picnic Ground" if index % 2 else "Pool / Resort")
        counts = (SanitaryEstablishment.objects.count(), Resort.objects.count(), ActivityLog.objects.count())
        with CaptureQueriesContext(connection) as large:
            self.assertEqual(len(self.browse(limit="50").data), 31)
        with CaptureQueriesContext(connection) as paged:
            self.assertEqual(len(self.browse(limit="5", offset="10").data), 5)
        self.assertEqual(len(large.captured_queries), len(small.captured_queries))
        self.assertEqual(len(paged.captured_queries), len(small.captured_queries))
        selects = [q["sql"] for q in paged.captured_queries if "api_sanitaryestablishment" in q["sql"]]
        self.assertEqual(len(selects), 1)
        self.assertIn("LIMIT 5", selects[0].upper())
        self.assertIn("OFFSET 10", selects[0].upper())
        writes = [q for q in large.captured_queries + paged.captured_queries
                  if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
        self.assertEqual(writes, [])
        self.assertEqual((SanitaryEstablishment.objects.count(), Resort.objects.count(),
                          ActivityLog.objects.count()), counts)


@override_settings(USE_SEED_DATA=False)
class EstablishmentCandidatesBrowseHTTPTests(BrowseFixture, LiveServerTestCase):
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

    def test_real_http_linked_establishment_leaves_browse_and_returns_after_unlink(self):
        status, rows = self.http(URL)
        self.assertEqual((status, [row["id"] for row in rows]), (200, [self.beach.pk]))
        other = make_resort(602, "Synthetic Second Resort")
        status, _ = self.http(f"/api/sanitation/tourism-resorts/{other.pk}/link/",
                              body={"establishment_id": self.beach.pk, "confirm": True})
        self.assertEqual(status, 200)
        status, rows = self.http(URL)
        self.assertEqual((status, rows), (200, []))
        # Still found by search, with its link shown.
        status, rows = self.http(URL, {"q": "SP-2026-001"})
        self.assertEqual(rows[0]["linked_resort"], {"resort_id": 602, "resort_name": "Synthetic Second Resort"})
        status, _ = self.http(f"/api/sanitation/tourism-resorts/{other.pk}/unlink/", body={"confirm": True})
        self.assertEqual(status, 200)
        status, rows = self.http(URL)
        self.assertEqual((status, [row["id"] for row in rows]), (200, [self.beach.pk]))
