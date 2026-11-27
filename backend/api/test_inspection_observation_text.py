"""Exact observation text across web/mobile contracts; owned settings only."""
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.test import LiveServerTestCase, TestCase
from rest_framework.authtoken.models import Token

from api.models import SanitaryInspection, SanitaryRequirement
from api.serializers import SanitaryInspectionCreateSerializer
from api.test_inspection_write_safety import Fixture, WEB, MOBILE, detail


TEXT = "  First line\n\tSecond line  \n  "
FOLLOW_UP = "\n  Follow up\nKeep these spaces.  "


class ObservationContract(Fixture):
    http = False

    def setUp(self):
        super().setUp()
        self.token = Token.objects.create(user=self.user).key

    def request(self, method, path, data=None, authenticated=True):
        if not self.http:
            client = self.client if authenticated else self.api()
            if not authenticated:
                client.force_authenticate(None)
            response = getattr(client, method.lower())(path, data, format="json")
            return response.status_code, response.data
        headers = {"Content-Type": "application/json"}
        type(self).requests += 1
        if authenticated:
            headers["Authorization"] = "Token " + self.token
        request = Request(self.live_server_url + path, method=method, headers=headers,
                          data=None if data is None else json.dumps(data).encode())
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def create_draft(self, route=WEB, **extra):
        body = self.body(base=None)
        body.update(is_draft=True, findings=TEXT, remarks=FOLLOW_UP)
        body.update(extra)
        status, result = self.request("POST", route, body)
        self.assertEqual(status, 201, result)
        return result

    def assert_text(self, result, findings=TEXT, remarks=FOLLOW_UP):
        self.assertEqual(result["findings"], findings)
        self.assertEqual(result["remarks"], remarks)
        saved = SanitaryInspection.objects.get(pk=result["id"])
        self.assertEqual(saved.findings, findings)
        self.assertEqual(saved.remarks, remarks)

    def test_web_create_resume_save_finalize_exact_text(self):
        self.round_trip(WEB)

    def test_mobile_create_resume_save_finalize_exact_text(self):
        self.round_trip(MOBILE)

    def round_trip(self, route):
        permit = self.record.permit_status
        created = self.create_draft(route)
        self.assert_text(created)
        path = detail(created["id"])
        status, resumed = self.request("GET", path)
        self.assertEqual(status, 200)
        self.assert_text(resumed)
        edited = TEXT + "\n  Draft edit  "
        status, saved = self.request("PATCH", path, {"findings": edited, "remarks": FOLLOW_UP,
                                                     "is_draft": True})
        self.assertEqual(status, 200, saved)
        self.assert_text(saved, edited)
        status, finalized = self.request("PATCH", path, {"is_draft": False})
        self.assertEqual(status, 200, finalized)
        self.assert_text(finalized, edited)
        status, rejected = self.request("PATCH", path, {"findings": "replacement"})
        self.assertEqual(status, 409, rejected)
        self.assert_text(finalized, edited)
        self.record.refresh_from_db()
        self.assertEqual(self.record.permit_status, permit)

    def test_omission_preserves_both_fields(self):
        created = self.create_draft()
        status, saved = self.request("PATCH", detail(created["id"]), {"is_draft": True})
        self.assertEqual(status, 200, saved)
        self.assert_text(saved)

    def test_put_omission_and_individual_patch_do_not_erase_other_field(self):
        created = self.create_draft()
        body = self.body(base=None, draft=True)
        status, saved = self.request("PUT", detail(created["id"]), body)
        self.assertEqual(status, 200, saved)
        self.assert_text(saved)
        status, saved = self.request("PATCH", detail(created["id"]), {"findings": ""})
        self.assertEqual(status, 200, saved)
        self.assert_text(saved, "")

    def test_whitespace_only_and_empty_are_allowed_and_exact(self):
        for route in (WEB, MOBILE):
            for text in (" \t\n  ", ""):
                created = self.create_draft(route, findings=text, remarks=text)
                self.assert_text(created, text, text)
                status, saved = self.request("PATCH", detail(created["id"]),
                                             {"findings": "", "remarks": ""})
                self.assertEqual(status, 200, saved)
                self.assert_text(saved, "", "")

    def test_omitted_create_still_defaults_to_empty(self):
        body = self.body(base=None)
        body["is_draft"] = True
        status, created = self.request("POST", WEB, body)
        self.assertEqual(status, 201, created)
        self.assert_text(created, "", "")

    def test_null_remains_invalid_without_mutation(self):
        created = self.create_draft()
        for field in ("findings", "remarks"):
            status, result = self.request("PATCH", detail(created["id"]), {field: None})
            self.assertEqual(status, 400, result)
            self.assertIn(field, result)
        self.assert_text(created)

    def test_both_conflicts_preserve_stored_observations(self):
        created = self.create_draft()
        self.saved(day="2026-03-11")
        status, result = self.request("PATCH", detail(created["id"]),
                                     {"is_draft": False, "findings": "unsaved"})
        self.assertEqual(status, 409, result)
        self.assertEqual(result["code"], "inspection_state_changed")
        self.assert_text(created)
        # Another establishment avoids the deliberately stale base above.
        body = self.body(base=None)
        body.update(establishment=self.other.pk, is_draft=True, findings=TEXT, remarks=FOLLOW_UP)
        status, created = self.request("POST", WEB, body)
        self.assertEqual(status, 201, created)
        SanitaryRequirement.objects.create(business_type=self.kind, permit_size="sp",
                                          requirement_name="New requirement")
        status, result = self.request("PATCH", detail(created["id"]),
                                     {"is_draft": False, "remarks": "unsaved"})
        self.assertEqual(status, 409, result)
        self.assertEqual(result["code"], "requirements_changed")
        self.assert_text(created)

    def test_unauthenticated_access_stays_rejected(self):
        created = self.create_draft()
        status, _ = self.request("PATCH", detail(created["id"]), {"remarks": "replacement"}, False)
        self.assertEqual(status, 401)
        self.assert_text(created)


class ObservationTextTests(ObservationContract, TestCase):
    def test_serializer_optional_blank_null_contract(self):
        fields = SanitaryInspectionCreateSerializer().fields
        for name in ("findings", "remarks"):
            self.assertFalse(fields[name].required)
            self.assertTrue(fields[name].allow_blank)
            self.assertFalse(fields[name].allow_null)


class ObservationTextHTTPTests(ObservationContract, LiveServerTestCase):
    """Real WSGI listener, token authentication and HTTP serialization."""
    http = True
    host = "127.0.0.1"
    requests = 0

    @classmethod
    def tearDownClass(cls):
        try:
            super().tearDownClass()
        finally:
            print(f"Observation HTTP requests: {cls.requests}; loopback only, token authentication")
