"""SEC-NEW-1: local demo provisioning must never restore published credentials."""
import ast
from io import StringIO
import logging
import os
from pathlib import Path
import secrets
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.db import connection
from django.test import TestCase, override_settings

from api.management.commands import create_default_users as provision
from api.models import ROLE_TOURIST, Resort, SanitaryBusinessType, SanitaryEstablishment, UserProfile


@override_settings(DEBUG=True)
class DefaultUserSecurityTests(TestCase):
    def setUp(self):
        self.credentials = {
            "CAPSTONE_DEMO_PASSWORD_" + a["username"].upper(): secrets.token_urlsafe(32)
            for a in provision.DEFAULT_USERS
        }
        self.environment = patch.dict(os.environ, self.credentials, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.stdout, self.stderr, self.logs = StringIO(), StringIO(), StringIO()
        handler = logging.StreamHandler(self.logs)
        root = logging.getLogger()
        old_level = root.level
        root.setLevel(logging.DEBUG)
        self.addCleanup(root.setLevel, old_level)
        root.addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)

    def run_demo(self, authorized=True):
        # Call handle directly so RED failures test behavior, not unknown old CLI flags.
        provision.Command(stdout=self.stdout, stderr=self.stderr).handle(local_demo=authorized)

    def assert_no_credentials_disclosed(self, extra=()):
        output = self.stdout.getvalue() + self.stderr.getvalue() + self.logs.getvalue()
        self.assertTrue(all(value not in output for value in [*self.credentials.values(), *extra]),
                        "Credential appeared in captured output")

    def test_missing_credentials_fail_without_queries(self):
        with patch.dict(os.environ, {}, clear=True), self.assertNumQueries(0):
            with self.assertRaises(CommandError):
                self.run_demo()
        self.assertEqual(User.objects.count(), 0)

    def test_partial_credentials_fail_without_queries(self):
        partial = dict(list(self.credentials.items())[:-1])
        with patch.dict(os.environ, partial, clear=True), self.assertNumQueries(0):
            with self.assertRaises(CommandError):
                self.run_demo()
        self.assertEqual(User.objects.count(), 0)

    def test_invalid_credentials_fail_before_writes(self):
        key = next(reversed(self.credentials))
        for invalid in ["", "   ", "short", "12345678901234567890"]:
            with self.subTest(kind="invalid"), patch.dict(os.environ, {key: invalid}):
                with self.assertNumQueries(0), self.assertRaises(CommandError) as error:
                    self.run_demo()
                self.assertTrue(not invalid.strip() or invalid not in str(error.exception))
        self.assertEqual(User.objects.count(), 0)
        self.assert_no_credentials_disclosed()

    def test_missing_authorization_rejected_before_connection(self):
        with patch.object(connection, "ensure_connection") as connect:
            with self.assertRaises(CommandError):
                self.run_demo(authorized=False)
            connect.assert_not_called()

    @override_settings(DEBUG=False)
    def test_non_development_rejected_before_connection(self):
        with patch.object(connection, "ensure_connection") as connect:
            with self.assertRaises(CommandError):
                self.run_demo()
            connect.assert_not_called()

    def test_postgresql_shape_rejected_before_connection(self):
        config = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": "forbidden"}}
        with override_settings(DATABASES=config), patch.object(connection, "ensure_connection") as connect:
            with self.assertRaises(CommandError):
                self.run_demo()
            connect.assert_not_called()

    def make_relationships(self, owner):
        resort = Resort.objects.create(resort_id=901, resort_name="Synthetic demo resort",
                                       latitude=0, longitude=0, user=owner)
        kind = SanitaryBusinessType.objects.create(name="Synthetic demo type")
        establishment = SanitaryEstablishment.objects.create(
            business_name="Synthetic demo establishment", business_type=kind, user=owner)
        return resort, establishment

    def test_existing_users_and_relationships_unchanged(self):
        for account in provision.DEFAULT_USERS:
            user = User.objects.create_user(username=account["username"],
                password=secrets.token_urlsafe(32), first_name="Preserved", last_name="Person",
                is_staff=not account.get("is_staff", False),
                is_superuser=not account.get("is_superuser", False), is_active=False)
            UserProfile.objects.create(user=user, role=ROLE_TOURIST)
        original_owner = User.objects.create_user(username="original_synthetic_owner")
        resort, establishment = self.make_relationships(original_owner)
        UserProfile.objects.filter(user__username="resort_owner").update(resort=resort)
        before_users = list(User.objects.order_by("pk").values())
        before_profiles = list(UserProfile.objects.order_by("pk").values())
        self.run_demo()
        self.assertTrue(before_users == list(User.objects.order_by("pk").values()),
                        "Existing account fields changed")
        self.assertTrue(before_profiles == list(UserProfile.objects.order_by("pk").values()),
                        "Existing profile fields changed")
        resort.refresh_from_db()
        establishment.refresh_from_db()
        self.assertEqual(resort.user_id, original_owner.pk)
        self.assertEqual(establishment.user_id, original_owner.pk)

    def test_authorized_creation_and_repeat_are_idempotent(self):
        resort, establishment = self.make_relationships(None)
        self.run_demo()
        for account in provision.DEFAULT_USERS:
            user = User.objects.get(username=account["username"])
            value = self.credentials["CAPSTONE_DEMO_PASSWORD_" + user.username.upper()]
            self.assertTrue(user.check_password(value), "Explicit credential was not assigned")
            self.assertEqual(user.is_staff, account.get("is_staff", False))
            self.assertEqual(user.is_superuser, account.get("is_superuser", False))
            self.assertEqual(user.profile.role, account["role"])
        resort.refresh_from_db()
        establishment.refresh_from_db()
        self.assertEqual(resort.user.username, "resort_owner")
        self.assertEqual(establishment.user.username, "establishment_owner")
        before = list(User.objects.order_by("pk").values())
        replacement = {key: secrets.token_urlsafe(32) for key in self.credentials}
        with patch.dict(os.environ, replacement):
            self.run_demo()
        self.assertTrue(before == list(User.objects.order_by("pk").values()), "Rerun changed users")
        self.assert_no_credentials_disclosed(extra=replacement.values())
        self.assert_no_credentials_disclosed()

    def test_batch_rolls_back_on_late_failure(self):
        real_create = UserProfile.objects.create
        count = 0
        def fail_later(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise RuntimeError("Synthetic creation failure")
            return real_create(*args, **kwargs)
        with patch.object(UserProfile.objects, "create", side_effect=fail_later):
            with self.assertRaises(RuntimeError):
                self.run_demo()
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(UserProfile.objects.count(), 0)
        self.assertEqual(self.stdout.getvalue(), "")
        self.assert_no_credentials_disclosed()

    def test_validator_error_does_not_echo_secret(self):
        value = next(iter(self.credentials.values()))
        # A custom validator could include its input in ValidationError text.
        with patch("django.contrib.auth.password_validation.validate_password",
                   side_effect=ValidationError(value)):
            with self.assertRaises(CommandError) as error:
                self.run_demo()
        self.assertTrue(value not in str(error.exception), "Validator leaked a credential")
        self.assert_no_credentials_disclosed()

    def test_cli_accepts_explicit_local_demo_flag(self):
        call_command("create_default_users", "--local-demo", stdout=self.stdout, stderr=self.stderr)
        self.assertEqual(User.objects.count(), len(provision.DEFAULT_USERS))
        self.assert_no_credentials_disclosed()

    def test_no_bundled_password_values(self):
        tree = ast.parse(Path(provision.__file__).read_text(encoding="utf-8"))
        entries = [v for node in ast.walk(tree) if isinstance(node, ast.Dict)
                   for k, v in zip(node.keys, node.values)
                   if isinstance(k, ast.Constant) and k.value == "password"]
        self.assertFalse(entries, "Bundled password entries remain")

    def test_new_demo_owners_do_not_take_owned_records(self):
        owner = User.objects.create_user(username="preserved_synthetic_owner")
        resort, establishment = self.make_relationships(owner)
        self.run_demo()
        resort.refresh_from_db()
        establishment.refresh_from_db()
        self.assertEqual(resort.user_id, owner.pk)
        self.assertEqual(establishment.user_id, owner.pk)

    def test_cli_without_authorization_fails_without_queries(self):
        with self.assertNumQueries(0), self.assertRaises(CommandError):
            call_command("create_default_users", stdout=self.stdout, stderr=self.stderr)

    def test_secondary_postgresql_database_rejected_before_connection(self):
        config = dict(connection.settings_dict)
        databases = {"default": config, "other": {"ENGINE": "django.db.backends.postgresql"}}
        with override_settings(DATABASES=databases), patch.object(connection, "ensure_connection") as connect:
            with self.assertRaises(CommandError):
                self.run_demo()
            connect.assert_not_called()

    @override_settings(DATABASE_ROUTERS=[object()])
    def test_database_router_rejected_before_connection(self):
        with patch.object(connection, "ensure_connection") as connect:
            with self.assertRaises(CommandError):
                self.run_demo()
            connect.assert_not_called()

    def test_existing_account_without_profile_is_not_repaired(self):
        user = User.objects.create_user(username="system_admin", password=secrets.token_urlsafe(32))
        before = User.objects.filter(pk=user.pk).values().get()
        self.run_demo()
        self.assertTrue(before == User.objects.filter(pk=user.pk).values().get())
        self.assertFalse(UserProfile.objects.filter(user=user).exists())
