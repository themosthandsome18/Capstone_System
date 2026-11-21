"""SAN-25a: permanent, reprintable owner tracking codes (encrypted copy + keyed hash).

Run isolated, from backend:
    venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_tracking_code_reprint
"""
import hashlib
import hmac
import io
import json
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core.cache import caches
from django.core.management import CommandError, call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import ActivityLog, SanitaryBusinessType, SanitaryEstablishment, UserProfile

HASH_KEY = "synthetic-tracking-hash-key"
# Generated at test time; never a real key.
ENC_KEY = Fernet.generate_key().decode()
OTHER_KEY = Fernet.generate_key().decode()
PORTAL = "/api/mobile/sanitation/establishment-status/"
NOT_CONFIGURED = "Tracking code encryption is not configured"


def code_hash(code, key=HASH_KEY):
    body = code.replace("MBN-", "").replace("-", "")
    return hmac.new(key.encode(), body.encode(), hashlib.sha256).hexdigest()


class Fixture:
    def setUp(self):
        caches["throttle"].clear()
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic Reprint Eatery", inspection_frequency="monthly")
        self.est = SanitaryEstablishment.objects.create(
            business_name="Synthetic Reprint Eatery One", owner_name="Synthetic Owner", business_type=self.kind,
            barangay="Daungan", address="Synthetic address", permit_number="SP-2026-9001")
        self.other = SanitaryEstablishment.objects.create(
            business_name="Synthetic Reprint Eatery Two", owner_name="Synthetic Owner", business_type=self.kind,
            barangay="Daungan", address="Synthetic address")
        self.staff = self.user("sanitation", "synthetic_reprint_staff")

    def user(self, role, username):
        account = User.objects.create_user(username, first_name="Synthetic", last_name="Staff")
        if role is not None:
            UserProfile.objects.create(user=account, role=role)
        return account

    def client_for(self, account=None):
        client = APIClient()
        if account is not None:
            client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.get_or_create(user=account)[0].key)
        return client

    def url(self, establishment=None, reset=False):
        return f"/api/sanitation/establishments/{(establishment or self.est).pk}/tracking-code/" + ("reset/" if reset else "")

    def issue(self, account=None):
        return self.client_for(account or self.staff).post(self.url())

    def print_code(self, account=None, establishment=None):
        return self.client_for(account or self.staff).get(self.url(establishment))

    def reset(self, body, account=None):
        return self.client_for(account or self.staff).post(self.url(reset=True), body, format="json")

    def portal(self, code):
        caches["throttle"].clear()
        return APIClient().post(PORTAL, {"code": code}, format="json")


@override_settings(TRACKING_CODE_KEY=HASH_KEY, TRACKING_CODE_ENCRYPTION_KEY=ENC_KEY, USE_SEED_DATA=False)
class TrackingCodeCryptoTests(TestCase):
    def test_round_trip_and_rotation(self):
        from api.services.tracking_codes import decrypt_tracking_code, encrypt_tracking_code

        token = encrypt_tracking_code("MBN-7KQ4-XP2M")
        self.assertNotIn("7KQ4", token)
        self.assertEqual(decrypt_tracking_code(token), "MBN-7KQ4-XP2M")
        # A comma-separated list: the first key encrypts, every key decrypts.
        with override_settings(TRACKING_CODE_ENCRYPTION_KEY=f"{OTHER_KEY}, {ENC_KEY}"):
            self.assertEqual(decrypt_tracking_code(token), "MBN-7KQ4-XP2M")
            newer = encrypt_tracking_code("MBN-7KQ4-XP2M")
        with override_settings(TRACKING_CODE_ENCRYPTION_KEY=OTHER_KEY):
            self.assertEqual(decrypt_tracking_code(newer), "MBN-7KQ4-XP2M")

    def test_wrong_missing_or_invalid_key_fails_safely(self):
        from api.services.tracking_codes import (
            TrackingCodeEncryptionNotConfigured,
            TrackingCodeUnreadable,
            decrypt_tracking_code,
            encrypt_tracking_code,
        )

        token = encrypt_tracking_code("MBN-7KQ4-XP2M")
        with override_settings(TRACKING_CODE_ENCRYPTION_KEY=OTHER_KEY):
            with self.assertRaises(TrackingCodeUnreadable):
                decrypt_tracking_code(token)
        for bad in ("", "   ", "not-a-fernet-key", f"{ENC_KEY},not-a-key", ","):
            with override_settings(TRACKING_CODE_ENCRYPTION_KEY=bad):
                with self.assertRaises(TrackingCodeEncryptionNotConfigured, msg=bad):
                    encrypt_tracking_code("MBN-7KQ4-XP2M")
                with self.assertRaises(TrackingCodeEncryptionNotConfigured, msg=bad):
                    decrypt_tracking_code(token)

    def test_app_checks_pass_without_the_key(self):
        with override_settings(TRACKING_CODE_ENCRYPTION_KEY=""):
            call_command("check", stdout=io.StringIO())

    def test_the_field_is_not_editable_anywhere(self):
        field = SanitaryEstablishment._meta.get_field("tracking_code_encrypted")
        self.assertFalse(field.editable)
        self.assertTrue(field.null)


@override_settings(TRACKING_CODE_KEY=HASH_KEY, TRACKING_CODE_ENCRYPTION_KEY=ENC_KEY, USE_SEED_DATA=False)
class TrackingCodePrintTests(Fixture, TestCase):
    def test_issuing_stores_hash_and_encrypted_copy_and_print_returns_the_same_code(self):
        issued = self.issue()
        self.assertEqual(issued.status_code, 200, issued.content)
        code = issued.json()["tracking_code"]
        self.assertTrue(issued.json()["reprintable"])
        row = SanitaryEstablishment.objects.get(pk=self.est.pk)
        self.assertEqual(row.tracking_code_hash, code_hash(code))
        self.assertTrue(row.tracking_code_encrypted)
        self.assertNotIn(code, row.tracking_code_encrypted)
        for _ in range(2):
            printed = self.print_code()
            self.assertEqual(printed.status_code, 200, printed.content)
            self.assertEqual(printed["Cache-Control"], "no-store")
            body = printed.json()
            self.assertEqual(body["tracking_code"], code)
            self.assertEqual(body["establishment"]["id"], self.est.pk)
            self.assertEqual(set(body), {"tracking_code", "issued_at", "issued_by", "establishment"})
        self.assertEqual(self.portal(code).status_code, 200)
        self.assertEqual(SanitaryEstablishment.objects.get(pk=self.est.pk).tracking_code_hash, row.tracking_code_hash)

    def test_hash_only_or_never_issued_is_409_no_reprintable_code(self):
        response = self.print_code()
        self.assertEqual((response.status_code, response.json()["code"]), (409, "no_reprintable_code"))
        self.assertEqual(response["Cache-Control"], "no-store")
        with override_settings(TRACKING_CODE_ENCRYPTION_KEY=""):
            issued = self.issue()
        self.assertEqual(issued.status_code, 200)
        self.assertFalse(issued.json()["reprintable"])
        row = SanitaryEstablishment.objects.get(pk=self.est.pk)
        self.assertIsNone(row.tracking_code_encrypted)
        self.assertEqual(self.portal(issued.json()["tracking_code"]).status_code, 200)
        response = self.print_code()
        self.assertEqual((response.status_code, response.json()["code"]), (409, "no_reprintable_code"))
        self.assertIn("reset", response.json()["detail"].lower())

    def test_a_stale_copy_that_does_not_match_the_hash_is_never_printed(self):
        code = self.issue().json()["tracking_code"]
        from api.services.tracking_codes import encrypt_tracking_code

        SanitaryEstablishment.objects.filter(pk=self.est.pk).update(
            tracking_code_encrypted=encrypt_tracking_code("MBN-2222-3333"))
        response = self.print_code()
        self.assertEqual((response.status_code, response.json()["code"]), (409, "no_reprintable_code"))
        self.assertNotIn("MBN-2222-3333", response.content.decode())
        self.assertNotIn(code, response.content.decode())

    def test_missing_or_invalid_encryption_key_is_503_lookup_still_works(self):
        code = self.issue().json()["tracking_code"]
        for bad in ("", "not-a-fernet-key"):
            with override_settings(TRACKING_CODE_ENCRYPTION_KEY=bad):
                for response in (self.print_code(), self.reset({"confirm": True})):
                    self.assertEqual(response.status_code, 503, bad)
                    self.assertIn(NOT_CONFIGURED, response.json()["detail"])
                    self.assertEqual(response["Cache-Control"], "no-store")
                    self.assertNotIn(code, response.content.decode())
                self.assertEqual(self.portal(code).status_code, 200)
        self.assertEqual(SanitaryEstablishment.objects.get(pk=self.est.pk).tracking_code_hash, code_hash(code))

    def test_a_copy_encrypted_with_another_key_is_503_not_plaintext(self):
        code = self.issue().json()["tracking_code"]
        with override_settings(TRACKING_CODE_ENCRYPTION_KEY=OTHER_KEY):
            response = self.print_code()
        self.assertEqual((response.status_code, response.json()["code"]), (503, "encryption_key_mismatch"))
        self.assertNotIn(code, response.content.decode())

    def test_print_logs_once_without_the_code(self):
        code = self.issue().json()["tracking_code"]
        before = ActivityLog.objects.count()
        self.print_code()
        self.assertEqual(ActivityLog.objects.count(), before + 1)
        log = ActivityLog.objects.order_by("-id").first()
        self.assertIn("viewed for printing", log.record_label)
        self.assertEqual(log.record_id, str(self.est.pk))
        for row in ActivityLog.objects.values():
            self.assertNotIn(code, json.dumps(row, default=str))
            self.assertNotIn(code.replace("MBN-", "").replace("-", ""), json.dumps(row, default=str))

    def test_unknown_establishment_and_methods(self):
        response = self.client_for(self.staff).get("/api/sanitation/establishments/999999/tracking-code/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response["Cache-Control"], "no-store")
        for method in ("put", "patch", "delete"):
            response = getattr(self.client_for(self.staff), method)(self.url())
            self.assertEqual(response.status_code, 405, method)
            self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(self.client_for(self.staff).get(self.url(reset=True)).status_code, 405)

    def test_code_and_copy_never_appear_in_records_or_logs(self):
        code = self.issue().json()["tracking_code"]
        self.print_code()
        token = SanitaryEstablishment.objects.get(pk=self.est.pk).tracking_code_encrypted
        client = self.client_for(self.staff)
        for path in ("/api/sanitation/establishments/", f"/api/sanitation/establishments/{self.est.pk}/"):
            text = client.get(path).content.decode()
            for secret in (code, token, "tracking_code_encrypted", "tracking_code_hash"):
                self.assertNotIn(secret, text, path)
        logs = json.dumps(list(ActivityLog.objects.values()), default=str)
        self.assertNotIn(code, logs)
        self.assertNotIn(token, logs)


@override_settings(TRACKING_CODE_KEY=HASH_KEY, TRACKING_CODE_ENCRYPTION_KEY=ENC_KEY, USE_SEED_DATA=False)
class TrackingCodeResetTests(Fixture, TestCase):
    def test_confirm_must_be_json_true_and_nothing_changes_otherwise(self):
        code = self.issue().json()["tracking_code"]
        before = SanitaryEstablishment.objects.filter(pk=self.est.pk).values(
            "tracking_code_hash", "tracking_code_encrypted", "tracking_code_issued_at").get()
        for body in ({}, {"confirm": False}, {"confirm": "true"}, {"confirm": 1}, {"confirm": "yes"}, {"confirm": None}):
            response = self.reset(body)
            self.assertEqual(response.status_code, 400, body)
            self.assertEqual(response["Cache-Control"], "no-store")
        after = SanitaryEstablishment.objects.filter(pk=self.est.pk).values(
            "tracking_code_hash", "tracking_code_encrypted", "tracking_code_issued_at").get()
        self.assertEqual(after, before)
        self.assertEqual(self.portal(code).status_code, 200)

    def test_reset_returns_a_new_code_once_old_stops_working_new_is_reprintable(self):
        old = self.issue().json()["tracking_code"]
        old_row = SanitaryEstablishment.objects.filter(pk=self.est.pk).values(
            "tracking_code_hash", "tracking_code_encrypted").get()
        before_logs = ActivityLog.objects.count()
        response = self.reset({"confirm": True})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        new = response.json()["tracking_code"]
        self.assertNotEqual(new, old)
        self.assertEqual(set(response.json()), {"tracking_code", "issued_at", "issued_by", "establishment"})
        row = SanitaryEstablishment.objects.filter(pk=self.est.pk).values(
            "tracking_code_hash", "tracking_code_encrypted").get()
        self.assertNotEqual(row["tracking_code_hash"], old_row["tracking_code_hash"])
        self.assertNotEqual(row["tracking_code_encrypted"], old_row["tracking_code_encrypted"])
        self.assertEqual(row["tracking_code_hash"], code_hash(new))
        self.assertEqual(self.portal(old).status_code, 404)
        self.assertEqual(self.portal(new).status_code, 200)
        self.assertEqual(self.print_code().json()["tracking_code"], new)
        self.assertEqual(ActivityLog.objects.count(), before_logs + 2)  # reset + print
        labels = list(ActivityLog.objects.order_by("-id").values_list("record_label", flat=True)[:2])
        self.assertTrue(any("reset" in label for label in labels), labels)
        for label in ActivityLog.objects.values_list("record_label", flat=True):
            self.assertNotIn(new, label)
            self.assertNotIn(old, label)

    def test_reset_works_for_a_never_issued_or_legacy_record(self):
        response = self.reset({"confirm": True})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.print_code().json()["tracking_code"], response.json()["tracking_code"])

    def test_hash_and_copy_change_together_or_not_at_all(self):
        self.issue()
        before = SanitaryEstablishment.objects.filter(pk=self.est.pk).values(
            "tracking_code_hash", "tracking_code_encrypted").get()
        original_save = SanitaryEstablishment.save

        def failing_save(instance, *args, **kwargs):
            original_save(instance, *args, **kwargs)
            raise RuntimeError("synthetic failure after the write")

        with patch.object(SanitaryEstablishment, "save", failing_save):
            with self.assertRaises(RuntimeError):
                self.reset({"confirm": True})
        after = SanitaryEstablishment.objects.filter(pk=self.est.pk).values(
            "tracking_code_hash", "tracking_code_encrypted").get()
        self.assertEqual(after, before)

    def test_role_matrix_for_print_and_reset(self):
        self.issue()
        for role in ("sanitation", "admin"):
            account = self.user(role, f"ok_{role}")
            self.assertEqual(self.print_code(account).status_code, 200, role)
            self.assertEqual(self.reset({"confirm": True}, account).status_code, 200, role)
        for role in ("tourism", "tourist", "resort", "establishment", None):
            account = self.user(role, f"denied_{role}")
            self.assertEqual(self.print_code(account).status_code, 403, role)
            self.assertEqual(self.reset({"confirm": True}, account).status_code, 403, role)
        anonymous = APIClient()
        for response in (anonymous.get(self.url()), anonymous.post(self.url(reset=True), {"confirm": True}, format="json")):
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response["Cache-Control"], "no-store")


@override_settings(TRACKING_CODE_KEY=HASH_KEY, TRACKING_CODE_ENCRYPTION_KEY=ENC_KEY, USE_SEED_DATA=False)
class RegenerateTrackingCodesCommandTests(Fixture, TestCase):
    def run_command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        call_command("regenerate_tracking_codes", *args, stdout=out, stderr=err)
        return out.getvalue() + err.getvalue()

    def snapshot(self):
        return list(SanitaryEstablishment.objects.order_by("pk").values_list(
            "pk", "tracking_code_hash", "tracking_code_encrypted", "tracking_code_issued_at"))

    def test_dry_run_changes_nothing_and_prints_counts_only(self):
        old = self.issue().json()["tracking_code"]
        before, logs = self.snapshot(), ActivityLog.objects.count()
        output = self.run_command()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(ActivityLog.objects.count(), logs)
        self.assertIn("DRY RUN", output)
        self.assertIn("2 establishment", output)
        self.assertNotIn(old, output)

    def test_apply_needs_yes_and_a_working_key(self):
        before = self.snapshot()
        with self.assertRaisesMessage(CommandError, "--yes"):
            self.run_command("--apply")
        for bad in ("", "not-a-fernet-key"):
            with override_settings(TRACKING_CODE_ENCRYPTION_KEY=bad):
                with self.assertRaisesMessage(CommandError, "TRACKING_CODE_ENCRYPTION_KEY"):
                    self.run_command("--apply", "--yes")
                with self.assertRaisesMessage(CommandError, "TRACKING_CODE_ENCRYPTION_KEY"):
                    self.run_command()
        with override_settings(TRACKING_CODE_KEY="", DEBUG=False):
            with self.assertRaisesMessage(CommandError, "TRACKING_CODE_KEY"):
                self.run_command("--apply", "--yes")
        self.assertEqual(self.snapshot(), before)

    def test_apply_yes_regenerates_every_establishment_and_never_prints_codes(self):
        old = self.issue().json()["tracking_code"]
        logs = ActivityLog.objects.count()
        output = self.run_command("--apply", "--yes", "--batch-size", "1")
        self.assertIn("2 establishment", output)
        self.assertIn("WARNING", output)
        self.assertEqual(self.portal(old).status_code, 404)
        printed = []
        for establishment in (self.est, self.other):
            response = self.print_code(establishment=establishment)
            self.assertEqual(response.status_code, 200, response.content)
            code = response.json()["tracking_code"]
            printed.append(code)
            self.assertNotIn(code, output)
            self.assertEqual(self.portal(code).status_code, 200)
        self.assertNotEqual(printed[0], printed[1])
        self.assertNotIn(old, output)
        summary = ActivityLog.objects.order_by("id")[logs]
        self.assertIn("regenerated", summary.record_label)
        self.assertIn("2", summary.record_label)
        # Running again regenerates again (old printed codes stop working).
        self.run_command("--apply", "--yes")
        self.assertEqual(self.portal(printed[0]).status_code, 404)

    def test_database_guard_mirrors_sec_new_2(self):
        from api.management.commands.regenerate_tracking_codes import database_allowed

        sqlite = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": "x"}}
        postgres = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": "x"}}
        self.assertTrue(database_allowed(sqlite, {}))
        self.assertFalse(database_allowed(postgres, {}))
        self.assertFalse(database_allowed(postgres, {"RENDER": "1"}))
        self.assertTrue(database_allowed(postgres, {"RENDER": "true"}))


class Migration0082Tests(TransactionTestCase):
    def test_0082_adds_and_removes_only_the_encrypted_column(self):
        executor = MigrationExecutor(connection)
        leaves = executor.loader.graph.leaf_nodes()
        before = [("api", "0081_sanitary_establishment_tourism_link")]
        table = SanitaryEstablishment._meta.db_table

        def columns():
            with connection.cursor() as cursor:
                return {col.name for col in connection.introspection.get_table_description(cursor, table)}

        try:
            executor.migrate(before)
            without = columns()
            self.assertNotIn("tracking_code_encrypted", without)
            executor = MigrationExecutor(connection)
            executor.migrate([("api", "0082_sanitaryestablishment_tracking_code_encrypted")])
            self.assertEqual(columns() - without, {"tracking_code_encrypted"})
            executor = MigrationExecutor(connection)
            executor.migrate(before)
            self.assertEqual(columns(), without)
        finally:
            MigrationExecutor(connection).migrate(leaves)
