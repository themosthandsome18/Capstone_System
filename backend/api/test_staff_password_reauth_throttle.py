"""Set-password re-authentication is rate-limited per ACTOR.

Wrong ``current_password`` attempts on POST /api/sanitation/staff/<id>/set-password/
are counted in the existing login admission table (SEC-NEW-3), keyed by the
acting user's id: 5 per 15 minutes. Further attempts get 429 without the
password being checked at all. Synthetic data only.
"""
from datetime import timedelta
import json
import secrets
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.contrib.auth.models import User
from django.test import LiveServerTestCase, TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import ROLE_ADMIN, ROLE_SANITATION, ActivityLog, LoginAdmissionBucket, UserProfile
from api.services import login_admission

LIMIT = 5
WINDOW = timedelta(seconds=900)


class ReauthFixture:
    def build(self):
        self.password = "Synthetic-actor-" + secrets.token_urlsafe(12)
        self.new_password = "Synthetic-new-" + secrets.token_urlsafe(12)
        self.manager = self.account("synthetic_reauth_manager", ROLE_SANITATION, "office")
        self.other_manager = self.account("synthetic_reauth_manager_two", ROLE_SANITATION, "office")
        self.admin = self.account("synthetic_reauth_admin", ROLE_ADMIN)
        self.field = self.account("synthetic_reauth_field", ROLE_SANITATION, "barangay_sanidad", first_name="Rita", last_name="Field")
        self.field_two = self.account("synthetic_reauth_field_two", ROLE_SANITATION, "household_surveyor")

    def account(self, username, role, kind="", **fields):
        user = User.objects.create_user(username=username, password=self.password, **fields)
        UserProfile.objects.create(user=user, role=role, sanitation_account_type=kind)
        Token.objects.create(user=user)
        return user

    def key(self, user):
        return Token.objects.get(user=user).key

    def payload(self, current):
        return {"new_password": self.new_password, "confirm_password": self.new_password, "current_password": current}

    def target_state(self, user):
        row = User.objects.get(pk=user.pk)
        return row.password, list(Token.objects.filter(user=user).values_list("key", flat=True))


@override_settings(USE_SEED_DATA=False)
class SetPasswordReauthThrottleTests(ReauthFixture, TestCase):
    def setUp(self):
        self.build()
        self.client = APIClient()

    def attempt(self, actor, target, current, **extra):
        self.client.credentials(HTTP_AUTHORIZATION="Token " + self.key(actor))
        return self.client.post(f"/api/sanitation/staff/{target.pk}/set-password/", self.payload(current), format="json", **extra)

    def test_after_five_wrong_attempts_the_sixth_is_refused_without_checking(self):
        before = self.target_state(self.field)
        for _ in range(LIMIT):
            self.assertEqual(self.attempt(self.manager, self.field, "wrong").status_code, 403)
        with patch.object(User, "check_password", side_effect=AssertionError("password must not be checked")) as check:
            response = self.attempt(self.manager, self.field, "wrong")
            self.assertEqual(response.status_code, 429, response.data)
            self.assertEqual(check.call_count, 0)
        self.assertIn("Too many incorrect password attempts", response.data["detail"])
        self.assertEqual(response.data.get("code"), "reauthentication_throttled")
        self.assertGreaterEqual(int(response["Retry-After"]), 1)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(self.target_state(self.field), before)

    def test_a_correct_password_during_the_lockout_is_still_refused(self):
        before = self.target_state(self.field)
        for _ in range(LIMIT):
            self.attempt(self.manager, self.field, "wrong")
        response = self.attempt(self.manager, self.field, self.password)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.target_state(self.field), before)
        self.assertFalse(User.objects.get(pk=self.field.pk).check_password(self.new_password))

    def test_it_works_again_after_the_window(self):
        for _ in range(LIMIT):
            self.attempt(self.manager, self.field, "wrong")
        real_now = login_admission._database_now
        with patch.object(login_admission, "_database_now", lambda connection: real_now(connection) + WINDOW + timedelta(seconds=1)):
            response = self.attempt(self.manager, self.field, self.password)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(User.objects.get(pk=self.field.pk).check_password(self.new_password))

    def test_the_window_has_not_passed_one_second_early(self):
        for _ in range(LIMIT):
            self.attempt(self.manager, self.field, "wrong")
        real_now = login_admission._database_now
        with patch.object(login_admission, "_database_now", lambda connection: real_now(connection) + WINDOW - timedelta(seconds=5)):
            self.assertEqual(self.attempt(self.manager, self.field, self.password).status_code, 429)

    def test_counts_are_per_actor_not_per_target_or_address(self):
        for target in (self.field, self.field_two, self.field, self.field_two, self.field):
            self.assertEqual(self.attempt(self.manager, target, "wrong").status_code, 403)
        # The limit follows the actor to every target...
        self.assertEqual(self.attempt(self.manager, self.field_two, self.password).status_code, 429)
        # ...but another manager, from the same address, is unaffected.
        self.assertEqual(self.attempt(self.other_manager, self.field_two, self.password).status_code, 200)
        self.assertEqual(self.attempt(self.admin, self.field, "wrong", REMOTE_ADDR="10.0.0.9").status_code, 403)

    def test_a_correct_password_clears_its_own_reservation_and_does_not_count(self):
        for _ in range(LIMIT - 1):
            self.attempt(self.manager, self.field, "wrong")
        self.assertEqual(self.attempt(self.manager, self.field, self.password).status_code, 200)
        # Still one wrong attempt left in the window: the successful one did not use it up.
        self.assertEqual(self.attempt(self.manager, self.field_two, "wrong").status_code, 403)
        self.assertEqual(self.attempt(self.manager, self.field_two, "wrong").status_code, 429)

    def test_validator_and_mismatch_errors_after_a_correct_password_do_not_count(self):
        self.client.credentials(HTTP_AUTHORIZATION="Token " + self.key(self.manager))
        for _ in range(LIMIT + 2):
            response = self.client.post(f"/api/sanitation/staff/{self.field.pk}/set-password/", {
                "new_password": "password123", "confirm_password": "password123", "current_password": self.password,
            }, format="json")
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.attempt(self.manager, self.field, self.password).status_code, 200)

    def test_refused_actors_never_reach_the_counter(self):
        before = LoginAdmissionBucket.objects.count()
        self.client.credentials(HTTP_AUTHORIZATION="Token " + self.key(self.field))
        for _ in range(LIMIT + 2):
            self.assertEqual(self.client.post(f"/api/sanitation/staff/{self.field_two.pk}/set-password/",
                                              self.payload("wrong"), format="json").status_code, 403)
        self.assertEqual(LoginAdmissionBucket.objects.count(), before)

    def test_wrong_attempts_are_audited_without_any_password(self):
        for _ in range(LIMIT):
            self.attempt(self.manager, self.field, "wrong-" + self.password)
        self.attempt(self.manager, self.field, "wrong-" + self.password)
        rows = list(ActivityLog.objects.filter(record_type="User").order_by("pk").values("user_id", "record_id", "record_label"))
        self.assertEqual(len(rows), LIMIT)
        for row in rows:
            self.assertEqual((row["user_id"], row["record_id"]), (self.manager.pk, str(self.field.pk)))
            self.assertEqual(row["record_label"], "Failed password reset for Rita Field (synthetic_reauth_field): incorrect current password")
        text = json.dumps(list(ActivityLog.objects.values()), default=str) + json.dumps(list(LoginAdmissionBucket.objects.values()), default=str)
        for secret in (self.password, self.new_password, "wrong-" + self.password):
            self.assertNotIn(secret, text)
        # The counter key never holds a raw user id or username.
        for key in LoginAdmissionBucket.objects.values_list("key", flat=True):
            self.assertRegex(key, r"^[aigr]:[0-9a-f]{64}$")

    def test_storage_failure_is_a_generic_503_and_changes_nothing(self):
        before = self.target_state(self.field)
        with patch.object(login_admission, "_database_now", side_effect=OverflowError("synthetic")):
            response = self.attempt(self.manager, self.field, self.password)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertNotIn("synthetic", json.dumps(response.data))
        self.assertEqual(self.target_state(self.field), before)


@override_settings(USE_SEED_DATA=False)
class SetPasswordReauthThrottleHTTPTests(ReauthFixture, LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        self.build()

    def http(self, target, current, actor=None):
        request = Request(f"{self.live_server_url}/api/sanitation/staff/{target.pk}/set-password/", method="POST",
                          data=json.dumps(self.payload(current)).encode(),
                          headers={"Content-Type": "application/json", "Authorization": "Token " + self.key(actor or self.manager)})
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read() or b"null"), dict(response.headers)

    def test_real_http_sixth_wrong_attempt_is_429_and_the_target_is_untouched(self):
        before = self.target_state(self.field)
        statuses = [self.http(self.field, "wrong")[0] for _ in range(LIMIT + 2)]
        self.assertEqual(statuses, [403] * LIMIT + [429, 429])
        status, body, headers = self.http(self.field, self.password)
        self.assertEqual(status, 429, body)
        self.assertIn("Too many incorrect password attempts", body["detail"])
        self.assertIn("Retry-After", headers)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(self.target_state(self.field), before)
        # The target's existing token still works on a real request.
        me = Request(self.live_server_url + "/api/auth/me/", headers={"Authorization": "Token " + self.key(self.field)})
        with urlopen(me, timeout=15) as response:
            self.assertEqual(response.status, 200)
