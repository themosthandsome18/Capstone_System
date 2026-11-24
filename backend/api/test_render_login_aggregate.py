"""Temporary aggregate policy; standalone disposable settings only."""
from datetime import timedelta
from io import StringIO
import logging
import os
import secrets
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import APIException
from rest_framework.test import APIClient

from api.models import LoginAdmissionBucket
from api.services import login_admission as service


@override_settings(LOGIN_CLIENT_IP_MODE="unverified", LOGIN_LOCAL_TEST_MODE=False)
class RenderAggregateTests(TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {"RENDER": "true"})
        environment.start()
        self.addCleanup(environment.stop)
        self.client = APIClient()
        self.password = secrets.token_urlsafe(32)
        self.user = User.objects.create_user("synthetic_render_member", password=self.password)

    def login(self, username="synthetic_render_member", valid=False, **headers):
        metadata = {"REMOTE_ADDR": "not-a-client-address", **headers}
        return self.client.post("/api/auth/login/", {
            "username": username, "password": self.password if valid else "synthetic-invalid-input",
        }, format="json", **metadata)

    def test_valid_render_login_returns_token_using_distinct_aggregate_scope(self):
        response = self.login(valid=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)
        self.assertEqual({key[0] for key in LoginAdmissionBucket.objects.values_list("key", flat=True)}, {"a", "g"})

    def test_existing_schema_accepts_aggregate_key_with_explicit_limit(self):
        self.assertEqual(service._limit("g:" + "a" * 64), 30)

    def test_sixth_account_failure_is_throttled(self):
        self.assertEqual([self.login().status_code for _ in range(6)], [401] * 5 + [429])

    def test_thirty_first_distinct_account_is_throttled(self):
        responses = [self.login(username=f"synthetic_missing_{i}") for i in range(31)]
        self.assertEqual([r.status_code for r in responses], [401] * 30 + [429])
        self.assertTrue(1 <= int(responses[-1]["Retry-After"]) <= 900)

    def test_aliases_keep_their_canonical_account_limit(self):
        names = ["sanitary_admin", "sanitation_admin", "SANITARY_ADMIN", "SANITATION_ADMIN"]
        self.assertEqual([self.login(username=names[i % 4]).status_code for i in range(6)], [401] * 5 + [429])

    def test_headers_and_proxy_socket_cannot_rotate_aggregate_identity(self):
        variants = [{}, {"HTTP_CF_CONNECTING_IP": "203.0.113.1"},
            {"HTTP_X_FORWARDED_FOR": "203.0.113.2, 2001:db8::1"},
            {"HTTP_X_REAL_IP": "malformed"}, {"HTTP_CF_CONNECTING_IP": ""},
            {"HTTP_CF_CONNECTING_IP": "203.0.113.3, 203.0.113.4"},
            {"HTTP_CF_CONNECTING_IP": "2001:db8::2", "HTTP_X_REAL_IP": "203.0.113.5"},
            {"REMOTE_ADDR": "2001:db8::3", "HTTP_CF_CONNECTING_IP": ["forged", "duplicate"]}]
        for i in range(31):
            response = self.login(username=f"synthetic_rotating_{i}", **variants[i % len(variants)])
            self.assertEqual(response.status_code, 401 if i < 30 else 429)
        self.assertEqual(LoginAdmissionBucket.objects.filter(key__startswith="g:").count(), 1)
        self.assertFalse(LoginAdmissionBucket.objects.filter(key__startswith="i:").exists())

    @override_settings(DEBUG=True, LOGIN_CLIENT_IP_MODE="direct", LOGIN_LOCAL_TEST_MODE=True)
    def test_settings_cannot_enable_direct_ip_on_render(self):
        self.assertEqual(self.login(valid=True, REMOTE_ADDR="").status_code, 200)
        self.assertEqual(LoginAdmissionBucket.objects.filter(key__startswith="g:").count(), 1)

    def test_success_removes_only_own_reservations(self):
        for i in range(4):
            self.assertEqual(self.login(username=f"synthetic_failure_{i}").status_code, 401)
        for _ in range(3):
            self.assertEqual(self.login(valid=True).status_code, 200)
        bucket = LoginAdmissionBucket.objects.get(key__startswith="g:")
        self.assertEqual(len(bucket.entries), 4)
        self.assertTrue(all(entry["state"] == "failed" for entry in bucket.entries))

    def test_storage_failure_prevents_authentication(self):
        with patch.object(service, "reserve", side_effect=service.StorageUnavailable()), \
                patch("api.auth_views.authenticate") as authenticate:
            response = self.login(valid=True)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("token", response.data)
        authenticate.assert_not_called()

    def test_pending_global_capacity_expires_without_active_cleanup_eviction(self):
        from api.services.login_client_ip import login_source
        from django.test import RequestFactory
        source = login_source(RequestFactory().post("/"))
        started = timezone.now()
        with patch.object(service, "_database_now", return_value=started):
            reservations = [service.reserve(f"synthetic_pending_{i}", source) for i in range(30)]
            self.assertEqual(service.cleanup_expired(), 0)
            with self.assertRaises(APIException) as blocked:
                service.reserve("synthetic_over_capacity", source)
            self.assertEqual(blocked.exception.status_code, 429)
        with patch.object(service, "_database_now", return_value=started + timedelta(seconds=900)):
            callback = lambda: self.fail("Expired reservation issued a token")
            with self.assertRaises(APIException):
                service.finalize(reservations[0], True, on_success=callback)
            self.assertIsNotNone(service.reserve("synthetic_after_expiry", source))

    def test_generic_failure_and_no_credential_logging(self):
        output = StringIO()
        handler = logging.StreamHandler(output)
        logger = logging.getLogger()
        logger.addHandler(handler)
        try:
            response = self.login(valid=True, username="synthetic_missing")
        finally:
            logger.removeHandler(handler)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data, {"detail": "Invalid username or password."})
        self.assertTrue(self.password not in str(response.data) + output.getvalue(),
                        "A supplied credential appeared in response or logs")
