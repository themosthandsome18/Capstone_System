"""Staff / Inspector Accounts: who may manage which sanitation account.

Office staff and field accounts share role "sanitation"; the profile marker
``sanitation_account_type`` decides. Every check looks at BOTH the actor and the
target. Synthetic data only.
"""
import json
import logging
import secrets
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.contrib.auth.models import User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import LiveServerTestCase, TestCase, TransactionTestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    ROLE_ADMIN,
    ROLE_ESTABLISHMENT,
    ROLE_RESORT,
    ROLE_SANITATION,
    ROLE_TOURISM,
    ActivityLog,
    UserProfile,
)

PREFIXES = ("/api/sanitation/staff/", "/api/v1/sanitation/staff/")
FIELD_TYPES = ("barangay_sanidad", "establishment_inspector", "household_surveyor")


class StaffFixture:
    def build(self):
        self.password = "Synthetic-actor-" + secrets.token_urlsafe(12)
        self.new_password = "Synthetic-new-" + secrets.token_urlsafe(12)
        self.admin = self.account("synthetic_admin", ROLE_ADMIN)
        self.manager = self.account("synthetic_manager", ROLE_SANITATION, "office")
        self.colleague = self.account("synthetic_colleague", ROLE_SANITATION, "office")
        self.unclassified = self.account("synthetic_unclassified", ROLE_SANITATION, "")
        self.field = self.account("synthetic_field", ROLE_SANITATION, "establishment_inspector",
                                  first_name="Field", last_name="Person", email="field@example.invalid")
        self.other_fields = [self.account(f"synthetic_{kind}", ROLE_SANITATION, kind) for kind in FIELD_TYPES]
        self.tourism = self.account("synthetic_tourism", ROLE_TOURISM)
        self.establishment = self.account("synthetic_establishment", ROLE_ESTABLISHMENT)
        self.resort = self.account("synthetic_resort", ROLE_RESORT)

    def account(self, username, role, kind="", **fields):
        user = User.objects.create_user(username=username, password=self.password, **fields)
        UserProfile.objects.create(user=user, role=role, sanitation_account_type=kind)
        Token.objects.create(user=user)
        return user

    def key(self, user):
        return Token.objects.get(user=user).key

    def snapshot(self, audit=True):
        # Every persisted column, including password hashes, roles, types, tokens and (optionally) audit rows.
        models = (User, UserProfile, Token, ActivityLog) if audit else (User, UserProfile, Token)
        return [list(model.objects.order_by("pk").values()) for model in models]


@override_settings(USE_SEED_DATA=False)
class StaffAccountManagementTests(StaffFixture, TestCase):
    def setUp(self):
        self.build()
        self.client = APIClient()

    def as_(self, user):
        self.client.credentials(HTTP_AUTHORIZATION="Token " + self.key(user))

    def detail(self, user, prefix=PREFIXES[0]):
        return f"{prefix}{user.pk}/"

    def set_password_url(self, user, prefix=PREFIXES[0]):
        return f"{prefix}{user.pk}/set-password/"

    def set_password(self, actor, target, new=None, confirm=None, current=None, prefix=PREFIXES[0]):
        self.as_(actor)
        new = self.new_password if new is None else new
        return self.client.post(self.set_password_url(target, prefix), {
            "new_password": new, "confirm_password": new if confirm is None else confirm,
            "current_password": self.password if current is None else current,
        }, format="json")

    def assert_unchanged(self, before, response, status_code):
        self.assertEqual(response.status_code, status_code, getattr(response, "data", None))
        self.assertEqual(self.snapshot(), before)

    # -- manager: field accounts only ------------------------------------------------------------

    def test_manager_lists_and_reads_only_field_accounts(self):
        for prefix in PREFIXES:
            self.as_(self.manager)
            response = self.client.get(prefix)
            self.assertEqual(response.status_code, 200)
            usernames = {row["username"] for row in response.data}
            self.assertEqual(usernames, {self.field.username, *(u.username for u in self.other_fields)})
            self.assertTrue(all(row["can_edit"] for row in response.data))
            self.assertEqual(self.client.get(self.detail(self.field, prefix)).status_code, 200)

    def test_manager_edits_a_field_account(self):
        self.as_(self.manager)
        response = self.client.patch(self.detail(self.field), {
            "first_name": "Edited", "last_name": "Field", "email": "edited@example.invalid",
            "sanitation_account_type": "household_surveyor",
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        row = User.objects.get(pk=self.field.pk)
        self.assertEqual((row.first_name, row.last_name, row.email, row.profile.sanitation_account_type),
                         ("Edited", "Field", "edited@example.invalid", "household_surveyor"))
        self.assertEqual(row.profile.role, ROLE_SANITATION)
        labels = [log.record_label for log in ActivityLog.objects.filter(record_type="User").order_by("pk")]
        self.assertEqual(labels, [
            "Updated Edited Field (synthetic_field): first name, last name, email",
            "Classified Edited Field (synthetic_field) as Household Surveyor",
        ])

    def test_manager_deactivates_and_reactivates_a_field_account(self):
        self.as_(self.manager)
        for value, word in ((False, "Deactivated"), (True, "Activated")):
            response = self.client.patch(self.detail(self.field), {"is_active": value}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(User.objects.get(pk=self.field.pk).is_active, value)
        labels = [log.record_label for log in ActivityLog.objects.filter(record_type="User").order_by("pk")]
        self.assertEqual(labels, ["Field Person (synthetic_field) - Deactivated", "Field Person (synthetic_field) - Activated"])

    def test_manager_creates_only_field_accounts_with_django_validators(self):
        self.as_(self.manager)
        base = {"first_name": "New", "last_name": "Inspector", "username": "synthetic_new", "password": self.new_password}
        for kind in ("", "office", "unknown"):
            before = self.snapshot()
            self.assert_unchanged(before, self.client.post(PREFIXES[0], {**base, "sanitation_account_type": kind}, format="json"), 400)
        before = self.snapshot()
        self.assert_unchanged(before, self.client.post(PREFIXES[0], base, format="json"), 400)
        response = self.client.post(PREFIXES[0], {**base, "sanitation_account_type": "barangay_sanidad"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        created = User.objects.get(username="synthetic_new")
        self.assertEqual((created.profile.role, created.profile.sanitation_account_type, created.is_staff),
                         (ROLE_SANITATION, "barangay_sanidad", False))
        self.assertTrue(created.check_password(self.new_password))
        self.assertNotIn("password", response.data)

    def test_manager_sets_a_field_accounts_password_and_its_token_is_revoked(self):
        old_key = self.key(self.field)
        response = self.set_password(self.manager, self.field)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertFalse(Token.objects.filter(user=self.field).exists())
        probe = APIClient()
        probe.credentials(HTTP_AUTHORIZATION="Token " + old_key)
        self.assertEqual(probe.get("/api/auth/me/").status_code, 401)
        self.assertTrue(User.objects.get(pk=self.field.pk).check_password(self.new_password))
        self.assertEqual(ActivityLog.objects.filter(record_type="User").get().record_label,
                         "Password reset for Field Person (synthetic_field)")

    def test_manager_cannot_touch_office_unclassified_or_self(self):
        for target in (self.colleague, self.unclassified, self.manager):
            with self.subTest(target=target.username):
                self.as_(self.manager)
                before = self.snapshot()
                self.assert_unchanged(before, self.client.get(self.detail(target)), 403)
                self.assert_unchanged(before, self.client.patch(self.detail(target), {"first_name": "X"}, format="json"), 403)
                self.assert_unchanged(before, self.client.patch(self.detail(target), {"is_active": False}, format="json"), 403)
                self.assert_unchanged(before, self.set_password(self.manager, target), 403)

    def test_manager_cannot_classify_as_office_or_unclassified(self):
        self.as_(self.manager)
        for kind in ("office", "", "unknown"):
            before = self.snapshot()
            self.assert_unchanged(before, self.client.patch(self.detail(self.field), {"sanitation_account_type": kind}, format="json"), 400)

    def test_access_endpoint_tells_the_page_what_it_may_do(self):
        expected = {
            self.admin: ("admin", True, ["", "office", *FIELD_TYPES]),
            self.manager: ("manager", True, list(FIELD_TYPES)),
            self.unclassified: ("read_only", False, []),
        }
        for prefix in PREFIXES:
            for actor, (access, can_create, types) in expected.items():
                self.as_(actor)
                response = self.client.get(f"{prefix}access/")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Cache-Control"], "no-store")
                self.assertEqual((response.data["access"], response.data["can_create"],
                                  [row["value"] for row in response.data["account_types"]]), (access, can_create, types))
            for actor in (self.field, self.tourism, self.establishment, self.resort):
                self.as_(actor)
                self.assertEqual(self.client.get(f"{prefix}access/").status_code, 403)
    # -- out-of-scope targets ----------------------------------------------------------------------

    def test_admin_tourism_establishment_resort_targets_are_not_found(self):
        for actor in (self.admin, self.manager):
            for target in (self.admin, self.tourism, self.establishment, self.resort):
                with self.subTest(actor=actor.username, target=target.username):
                    self.as_(actor)
                    before = self.snapshot()
                    self.assert_unchanged(before, self.client.get(self.detail(target)), 404)
                    self.assert_unchanged(before, self.client.patch(self.detail(target), {"first_name": "X"}, format="json"), 404)
                    self.assert_unchanged(before, self.set_password(actor, target), 404)

    # -- field and unclassified actors --------------------------------------------------------------

    def test_field_actor_is_denied_everything_including_the_list(self):
        for actor in self.other_fields + [self.field]:
            for prefix in PREFIXES:
                with self.subTest(actor=actor.username, prefix=prefix):
                    self.as_(actor)
                    before = self.snapshot()
                    self.assert_unchanged(before, self.client.get(prefix), 403)
                    self.assert_unchanged(before, self.client.get(self.detail(self.other_fields[0], prefix)), 403)
                    self.assert_unchanged(before, self.client.post(prefix, {"first_name": "A", "last_name": "B", "username": "x_new",
                                                                        "password": self.new_password, "sanitation_account_type": "barangay_sanidad"}, format="json"), 403)
                    self.assert_unchanged(before, self.client.patch(self.detail(self.other_fields[0], prefix), {"first_name": "X"}, format="json"), 403)
                    self.assert_unchanged(before, self.set_password(actor, self.other_fields[0], prefix=prefix), 403)

    def test_unclassified_actor_keeps_todays_read_only_access(self):
        self.as_(self.unclassified)
        for prefix in PREFIXES:
            response = self.client.get(prefix)
            self.assertEqual(response.status_code, 200)
            usernames = {row["username"] for row in response.data}
            sanitation = set(User.objects.filter(profile__role=ROLE_SANITATION).values_list("username", flat=True))
            self.assertEqual(usernames, sanitation)
            self.assertFalse(any(row["can_edit"] for row in response.data))
            self.assertEqual(self.client.get(self.detail(self.field, prefix)).status_code, 200)
            before = self.snapshot()
            denied = self.client.patch(self.detail(self.field, prefix), {"first_name": "X"}, format="json")
            self.assert_unchanged(before, denied, 403)
            self.assertIn("Administrator privileges", denied.data["detail"])
            self.assert_unchanged(before, self.client.post(prefix, {"first_name": "A", "last_name": "B", "username": "x_new2",
                                                                "password": self.new_password}, format="json"), 403)
            self.assert_unchanged(before, self.set_password(self.unclassified, self.field, prefix=prefix), 403)

    def test_unauthenticated_and_other_modules_are_blocked(self):
        anonymous = APIClient()
        for prefix in PREFIXES:
            self.assertIn(anonymous.get(prefix).status_code, (401, 403))
            self.assertIn(anonymous.post(self.set_password_url(self.field, prefix), {}, format="json").status_code, (401, 403))
            for actor in (self.tourism, self.establishment, self.resort):
                self.as_(actor)
                before = self.snapshot()
                self.assert_unchanged(before, self.client.get(prefix), 403)
                self.assert_unchanged(before, self.set_password(actor, self.field, prefix=prefix), 403)

    # -- forbidden payloads -------------------------------------------------------------------------

    def test_role_and_privilege_fields_are_rejected(self):
        for actor in (self.manager, self.admin):
            for payload in ({"role": ROLE_ADMIN}, {"is_superuser": True}, {"is_staff": True},
                            {"username": "renamed"}, {"profile": {"role": ROLE_ADMIN}}):
                with self.subTest(actor=actor.username, payload=payload):
                    self.as_(actor)
                    before = self.snapshot()
                    self.assert_unchanged(before, self.client.patch(self.detail(self.field), payload, format="json"), 400)
        self.as_(self.admin)
        before = self.snapshot()
        self.assert_unchanged(before, self.client.post(PREFIXES[0], {"first_name": "A", "last_name": "B", "username": "x_role",
                                                                 "password": self.new_password, "role": ROLE_ADMIN}, format="json"), 400)

    def test_password_in_patch_is_rejected(self):
        for actor in (self.manager, self.admin):
            self.as_(actor)
            before = self.snapshot()
            response = self.client.patch(self.detail(self.field), {"password": self.new_password}, format="json")
            self.assert_unchanged(before, response, 400)
            self.assertIn("set-password", response.data["detail"])

    # -- set-password rules -------------------------------------------------------------------------

    def test_wrong_current_password_is_refused_without_change(self):
        before = self.snapshot(audit=False)
        response = self.set_password(self.manager, self.field, current="not-the-actor-password")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(self.snapshot(audit=False), before)
        self.assertEqual(response.data.get("code"), "reauthentication_failed")
        # The refused attempt is audited (without any password).
        self.assertEqual(ActivityLog.objects.filter(record_type="User").get().record_label,
                         "Failed password reset for Field Person (synthetic_field): incorrect current password")

    def test_weak_or_mismatched_passwords_are_rejected(self):
        cases = {
            "too short": "Ab1!x",
            "common": "password123",
            "numeric": "8273649102738",
            "similar to username": "synthetic_field1",
        }
        for label, password in cases.items():
            with self.subTest(label):
                before = self.snapshot()
                response = self.set_password(self.manager, self.field, new=password)
                self.assert_unchanged(before, response, 400)
                self.assertEqual(response.data.get("field"), "new_password")
        before = self.snapshot()
        response = self.set_password(self.manager, self.field, confirm=self.new_password + "x")
        self.assert_unchanged(before, response, 400)
        self.assertEqual(response.data.get("field"), "confirm_password")
        before = self.snapshot()
        self.as_(self.manager)
        self.assert_unchanged(before, self.client.post(self.set_password_url(self.field), {}, format="json"), 400)

    def test_weak_password_on_create_is_rejected(self):
        self.as_(self.admin)
        before = self.snapshot()
        response = self.client.post(PREFIXES[0], {"first_name": "A", "last_name": "B", "username": "x_weak", "password": "password123"}, format="json")
        self.assert_unchanged(before, response, 400)
        self.assertEqual(response.data.get("field"), "password")

    def test_admin_keeps_full_management_and_may_classify_any_type(self):
        self.as_(self.admin)
        for kind in ("office", "", "barangay_sanidad"):
            response = self.client.patch(self.detail(self.unclassified), {"sanitation_account_type": kind}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(UserProfile.objects.get(user=self.unclassified).sanitation_account_type, kind)
        self.assertEqual(self.set_password(self.admin, self.colleague).status_code, 200)
        response = self.client.post(PREFIXES[0], {"first_name": "A", "last_name": "B", "username": "x_office",
                                                  "password": self.new_password, "sanitation_account_type": "office"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(User.objects.get(username="x_office").is_staff)
        labels = [log.record_label for log in ActivityLog.objects.filter(record_type="User").order_by("pk")]
        self.assertIn("Classified synthetic_unclassified (synthetic_unclassified) as Sanitation Office", labels)
        self.assertIn("Classified synthetic_unclassified (synthetic_unclassified) as Unclassified", labels)

    def test_no_password_in_responses_activity_log_or_captured_logs(self):
        records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage() + " " + repr(record.args))

        handler = Capture(level=logging.DEBUG)
        root = logging.getLogger()
        previous = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            bodies = []
            bodies.append(self.set_password(self.manager, self.field).content.decode())
            bodies.append(self.set_password(self.manager, self.other_fields[0], new="password123").content.decode())
            bodies.append(self.set_password(self.manager, self.other_fields[0], current="wrong-" + self.password).content.decode())
            self.as_(self.manager)
            bodies.append(self.client.post(PREFIXES[0], {"first_name": "A", "last_name": "B", "username": "x_pw",
                                                         "password": self.new_password + "2", "sanitation_account_type": "household_surveyor"},
                                           format="json").content.decode())
            bodies.append(self.client.get(PREFIXES[0]).content.decode())
        finally:
            root.removeHandler(handler)
            root.setLevel(previous)
        secrets_used = (self.new_password, self.new_password + "2", self.password, "password123")
        haystacks = bodies + records + [json.dumps(list(ActivityLog.objects.values()), default=str)]
        for secret in secrets_used:
            for text in haystacks:
                self.assertNotIn(secret, text)
        for body in bodies:
            self.assertNotIn('"password"', body)
            self.assertNotIn("pbkdf2", body)

    def test_every_staff_response_is_not_cached(self):
        self.as_(self.manager)
        responses = [self.client.get(PREFIXES[0]), self.client.get(self.detail(self.field)),
                     self.client.patch(self.detail(self.field), {"first_name": "Cache"}, format="json"),
                     self.set_password(self.manager, self.field, current="wrong")]
        for response in responses:
            self.assertEqual(response["Cache-Control"], "no-store")


@override_settings(USE_SEED_DATA=False)
class StaffPasswordResetHTTPTests(StaffFixture, LiveServerTestCase):
    """Real HTTP on an owned loopback server: the target's old token stops working
    on its next real request, and the new password signs in."""
    host = "127.0.0.1"

    def setUp(self):
        self.build()

    def http(self, path, body=None, method="GET", key=None):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Token " + key
        request = Request(self.live_server_url + path, method=method,
                          data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None), dict(response.headers)

    def test_real_http_reset_revokes_old_token_and_new_password_logs_in(self):
        old_key = self.key(self.field)
        self.assertEqual(self.http("/api/auth/me/", key=old_key)[0], 200)
        status, body, headers = self.http(f"/api/sanitation/staff/{self.field.pk}/set-password/", {
            "new_password": self.new_password, "confirm_password": self.new_password, "current_password": self.password,
        }, "POST", self.key(self.manager))
        self.assertEqual(status, 200, body)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertNotIn(self.new_password, json.dumps(body))
        self.assertEqual(self.http("/api/auth/me/", key=old_key)[0], 401)
        status, body, _ = self.http("/api/auth/login/", {"username": self.field.username, "password": self.password}, "POST")
        self.assertEqual(status, 401, body)
        status, body, _ = self.http("/api/auth/login/", {"username": self.field.username, "password": self.new_password}, "POST")
        self.assertEqual(status, 200, body)
        self.assertEqual(self.http("/api/auth/me/", key=body["token"])[0], 200)

    def test_real_http_field_actor_and_wrong_current_password_change_nothing(self):
        before = self.snapshot()
        status, _, _ = self.http(f"/api/sanitation/staff/{self.other_fields[0].pk}/set-password/", {
            "new_password": self.new_password, "confirm_password": self.new_password, "current_password": self.password,
        }, "POST", self.key(self.field))
        self.assertEqual(status, 403)
        status, body, _ = self.http(f"/api/sanitation/staff/{self.field.pk}/set-password/", {
            "new_password": self.new_password, "confirm_password": self.new_password, "current_password": "wrong",
        }, "POST", self.key(self.manager))
        self.assertEqual(status, 403, body)
        self.assertEqual(self.snapshot(audit=False), before[:3])
        self.assertEqual(ActivityLog.objects.count(), 1)  # only the audited wrong attempt
        self.assertEqual(self.http("/api/sanitation/staff/", key=self.key(self.field))[0], 403)


class SanitationAccountTypeMigrationTests(TransactionTestCase):
    """0086 adds one blank-default column: no row is touched, and it reverses cleanly."""

    BEFORE = [("api", "0085_sanitaryinspection_draft_provenance")]
    AFTER = [("api", "0086_userprofile_sanitation_account_type")]

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def columns(self):
        with connection.cursor() as cursor:
            return {c.name for c in connection.introspection.get_table_description(cursor, "api_userprofile")}

    def test_forwards_keeps_every_row_unclassified_and_backwards_drops_only_the_column(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.BEFORE)
        old = executor.loader.project_state(self.BEFORE).apps
        user_model, profile_model = old.get_model("auth", "User"), old.get_model("api", "UserProfile")
        profile_model.objects.all().delete()
        made = {}
        for role in ("admin", "tourism", "sanitation", "establishment", "tourist", "resort"):
            user = user_model.objects.create(username="mig_" + role, password="!unusable")
            profile_model.objects.create(user=user, role=role)
            made[user.pk] = role
        self.assertNotIn("sanitation_account_type", self.columns())

        executor = MigrationExecutor(connection)
        executor.migrate(self.AFTER)
        new = executor.loader.project_state(self.AFTER).apps
        rows = {p.user_id: (p.role, p.sanitation_account_type) for p in new.get_model("api", "UserProfile").objects.all()}
        self.assertEqual(rows, {pk: (role, "") for pk, role in made.items()})
        if connection.vendor == "postgresql":
            # Exactly what backend/cutover_wsgi.py requires of the physical column.
            with connection.cursor() as cursor:
                cursor.execute("SELECT udt_name, is_nullable, column_default, character_maximum_length FROM information_schema.columns "
                               "WHERE table_schema='public' AND table_name='api_userprofile' AND column_name='sanitation_account_type'")
                self.assertEqual(cursor.fetchone(), ("varchar", "NO", "''::character varying", 32))
        # A profile inserted without the column (the previous backend during the deploy) gets the default.
        with connection.cursor() as cursor:
            extra = user_model.objects.create(username="mig_old_insert", password="!unusable")
            cursor.execute("INSERT INTO api_userprofile (user_id, role) VALUES (%s, %s)", [extra.pk, "tourist"])
        self.assertEqual(new.get_model("api", "UserProfile").objects.get(user_id=extra.pk).sanitation_account_type, "")
        new.get_model("api", "UserProfile").objects.filter(user_id=extra.pk).delete()
        user_model.objects.filter(pk=extra.pk).delete()

        executor = MigrationExecutor(connection)
        executor.migrate(self.BEFORE)
        self.assertNotIn("sanitation_account_type", self.columns())
        back = executor.loader.project_state(self.BEFORE).apps
        self.assertEqual({p.user_id: p.role for p in back.get_model("api", "UserProfile").objects.all()}, made)

    def test_it_is_one_additive_migration_after_0085(self):
        import importlib

        migration = importlib.import_module("api.migrations.0086_userprofile_sanitation_account_type").Migration
        self.assertEqual(migration.dependencies, [("api", "0085_sanitaryinspection_draft_provenance")])
        self.assertEqual(len(migration.operations), 1)
        operation = migration.operations[0]
        self.assertEqual((type(operation).__name__, operation.model_name, operation.name),
                         ("AddField", "userprofile", "sanitation_account_type"))
        self.assertEqual(operation.field.default, "")
        self.assertEqual(operation.field.db_default, "")  # a real database default for the deploy window
        self.assertTrue(operation.field.blank)