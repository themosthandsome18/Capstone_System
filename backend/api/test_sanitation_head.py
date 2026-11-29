"""Staff / Inspector Accounts: the "Sanitation head" (option C).

A head is an account of role "sanitation", type "office", that is ALSO a member of
the Django auth group "Sanitation head". Both must hold. Heads manage office and
field accounts (never heads, never themselves); only admins make or unmake heads.
Synthetic data only. Real HTTP on an owned loopback server.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import secrets
import time
from unittest import skipUnless
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.apps import apps
from django.contrib.auth.models import Group, Permission, User
from django.db import connection, connections, transaction
from django.test import LiveServerTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import include, path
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

HEAD_GROUP = "Sanitation head"
STAFF = "/api/sanitation/staff/"
FIELD_TYPES = ["barangay_sanidad", "establishment_inspector", "household_surveyor"]

# Used only by the PostgreSQL race class (its runner has no api URLs of its own).
urlpatterns = [path("api/", include("api.urls"))]


class HeadFixture:
    def build(self):
        self.password = "Synthetic-actor-" + secrets.token_urlsafe(12)
        self.new_password = "Synthetic-new-" + secrets.token_urlsafe(12)
        self.admin = self.account("syn_admin", ROLE_ADMIN)
        self.head = self.account("syn_head", ROLE_SANITATION, "office", head=True, first_name="Hana", last_name="Head")
        self.head_two = self.account("syn_head_two", ROLE_SANITATION, "office", head=True)
        self.office = self.account("syn_office", ROLE_SANITATION, "office", first_name="Olga", last_name="Office")
        self.office_two = self.account("syn_office_two", ROLE_SANITATION, "office")
        self.field = self.account("syn_field", ROLE_SANITATION, "establishment_inspector", first_name="Fe", last_name="Field")
        self.unclassified = self.account("syn_unclassified", ROLE_SANITATION, "")
        # In the group but NOT office: must never count as a head.
        self.grouped_field = self.account("syn_grouped_field", ROLE_SANITATION, "barangay_sanidad", head=True)
        self.grouped_unclassified = self.account("syn_grouped_unclassified", ROLE_SANITATION, "", head=True)
        self.tourism = self.account("syn_tourism", ROLE_TOURISM)
        self.establishment = self.account("syn_establishment", ROLE_ESTABLISHMENT)
        self.resort = self.account("syn_resort", ROLE_RESORT)

    def account(self, username, role, kind="", head=False, **fields):
        user = User.objects.create_user(username=username, password=self.password, **fields)
        UserProfile.objects.create(user=user, role=role, sanitation_account_type=kind)
        Token.objects.create(user=user)
        if head:
            user.groups.add(Group.objects.get_or_create(name=HEAD_GROUP)[0])
        return user

    def key(self, user):
        return Token.objects.get(user=user).key

    def in_group(self, user):
        return User.objects.filter(pk=user.pk, groups__name=HEAD_GROUP).exists()

    def snapshot(self):
        through = User.groups.through
        return [list(model.objects.order_by("pk").values())
                for model in (User, UserProfile, Token, ActivityLog, Group, through)]

    def labels(self):
        return [log.record_label for log in ActivityLog.objects.filter(record_type="User").order_by("pk")]


class HttpMixin:
    def http(self, method, url, body=None, actor=None, key=None):
        headers = {"Content-Type": "application/json"}
        key = key or (self.key(actor) if actor else None)
        if key:
            headers["Authorization"] = "Token " + key
        request = Request(self.live_server_url + url, method=method,
                          data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            response = urlopen(request, timeout=20)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None), dict(response.headers)

    def detail(self, user):
        return f"{STAFF}{user.pk}/"

    def set_password(self, actor, target, new=None, current=None):
        new = new or self.new_password
        return self.http("POST", f"{STAFF}{target.pk}/set-password/", {
            "new_password": new, "confirm_password": new,
            "current_password": self.password if current is None else current}, actor)

    def assert_no_write(self, before, result, status_code):
        self.assertEqual(result[0], status_code, result[1])
        self.assertEqual(self.snapshot(), before)


@override_settings(USE_SEED_DATA=False)
class SanitationHeadHTTPTests(HeadFixture, HttpMixin, LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        self.build()

    # -- what each actor is told it may do -----------------------------------------------------

    def test_access_endpoint_reports_head_capability(self):
        expected = {
            self.admin: ("admin", True, False, True, ["", "office", *FIELD_TYPES]),
            self.head: ("head", True, True, False, ["office", *FIELD_TYPES]),
            self.office: ("manager", True, False, False, FIELD_TYPES),
            self.unclassified: ("read_only", False, False, False, []),
        }
        for actor, (access, can_create, is_head, can_assign, types) in expected.items():
            status_code, body, headers = self.http("GET", f"{STAFF}access/", actor=actor)
            self.assertEqual(status_code, 200, body)
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            self.assertEqual((body["access"], body["can_create"], body["is_head"], body["can_assign_head"],
                              [row["value"] for row in body["account_types"]]),
                             (access, can_create, is_head, can_assign, types), actor.username)
        # Group membership alone never makes a head: a grouped field account stays a field account.
        self.assertEqual(self.http("GET", f"{STAFF}access/", actor=self.grouped_field)[0], 403)
        self.assertEqual(self.http("GET", f"{STAFF}access/", actor=self.grouped_unclassified)[1]["access"], "read_only")

    def test_head_lists_office_and_field_accounts_with_edit_flags(self):
        status_code, rows, _ = self.http("GET", STAFF, actor=self.head)
        self.assertEqual(status_code, 200, rows)
        by_name = {row["username"]: row for row in rows}
        self.assertEqual(set(by_name), {"syn_head", "syn_head_two", "syn_office", "syn_office_two",
                                        "syn_field", "syn_grouped_field"})
        self.assertEqual({name for name, row in by_name.items() if row["can_edit"]},
                         {"syn_office", "syn_office_two", "syn_field", "syn_grouped_field"})
        self.assertEqual({name for name, row in by_name.items() if row["is_sanitation_head"]},
                         {"syn_head", "syn_head_two"})
        self.assertFalse(by_name["syn_grouped_field"]["is_sanitation_head"])

    # -- head: office and field accounts ----------------------------------------------------------

    def test_head_creates_office_and_field_accounts(self):
        base = {"first_name": "New", "last_name": "Person", "password": self.new_password}
        for username, kind in (("syn_new_office", "office"), ("syn_new_field", "household_surveyor")):
            status_code, body, _ = self.http("POST", STAFF, {**base, "username": username, "sanitation_account_type": kind}, self.head)
            self.assertEqual(status_code, 201, body)
            created = User.objects.get(username=username)
            self.assertEqual((created.profile.role, created.profile.sanitation_account_type, created.is_staff),
                             (ROLE_SANITATION, kind, False))
            self.assertFalse(self.in_group(created))
            self.assertFalse(body["is_sanitation_head"])
        for kind in ("", "unknown", None):
            before = self.snapshot()
            payload = {**base, "username": "syn_bad"}
            if kind is not None:
                payload["sanitation_account_type"] = kind
            self.assert_no_write(before, self.http("POST", STAFF, payload, self.head), 400)

    def test_head_edits_deactivates_and_reclassifies_office_and_field_accounts(self):
        status_code, body, _ = self.http("PATCH", self.detail(self.office), {"first_name": "Edited"}, self.head)
        self.assertEqual(status_code, 200, body)
        for value in (False, True):
            self.assertEqual(self.http("PATCH", self.detail(self.office), {"is_active": value}, self.head)[0], 200)
            self.assertEqual(User.objects.get(pk=self.office.pk).is_active, value)
        self.assertEqual(self.http("PATCH", self.detail(self.office), {"sanitation_account_type": "barangay_sanidad"}, self.head)[0], 200)
        self.assertEqual(UserProfile.objects.get(user=self.office).sanitation_account_type, "barangay_sanidad")
        self.assertEqual(self.http("PATCH", self.detail(self.field), {"sanitation_account_type": "office"}, self.head)[0], 200)
        self.assertEqual(UserProfile.objects.get(user=self.field).sanitation_account_type, "office")
        before = self.snapshot()
        self.assert_no_write(before, self.http("PATCH", self.detail(self.office_two), {"sanitation_account_type": ""}, self.head), 400)
        self.assertEqual(self.labels(), [
            "Updated Edited Office (syn_office): first name",
            "Edited Office (syn_office) - Deactivated",
            "Edited Office (syn_office) - Activated",
            "Classified Edited Office (syn_office) as Barangay Sanidad",
            "Classified Fe Field (syn_field) as Sanitation Office",
        ])

    def test_head_sets_an_office_password_and_the_old_token_stops_working(self):
        old_key = self.key(self.office)
        self.assertEqual(self.http("GET", "/api/auth/me/", key=old_key)[0], 200)
        status_code, body, headers = self.set_password(self.head, self.office)
        self.assertEqual(status_code, 200, body)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertNotIn(self.new_password, json.dumps(body))
        self.assertEqual(self.http("GET", "/api/auth/me/", key=old_key)[0], 401)
        status_code, body, _ = self.http("POST", "/api/auth/login/", {"username": "syn_office", "password": self.new_password})
        self.assertEqual(status_code, 200, body)
        self.assertEqual(self.labels(), ["Password reset for Olga Office (syn_office)"])

    def test_head_set_password_keeps_reauth_validators_and_the_429_limit(self):
        before = self.snapshot()
        self.assert_no_write(before, self.set_password(self.head, self.office, new="password123"), 400)
        for _ in range(5):
            self.assertEqual(self.set_password(self.head, self.office, current="wrong")[0], 403)
        password_before = User.objects.get(pk=self.office.pk).password
        status_code, body, headers = self.set_password(self.head, self.office)
        self.assertEqual(status_code, 429, body)
        self.assertEqual(body["code"], "reauthentication_throttled")
        self.assertGreaterEqual(int(headers["Retry-After"]), 1)
        self.assertEqual(User.objects.get(pk=self.office.pk).password, password_before)

    # -- head: what it may never do ---------------------------------------------------------------

    def test_head_cannot_touch_heads_including_itself(self):
        for target in (self.head_two, self.head):
            with self.subTest(target=target.username):
                before = self.snapshot()
                for result in (
                    self.http("PATCH", self.detail(target), {"first_name": "X"}, self.head),
                    self.http("PATCH", self.detail(target), {"is_active": False}, self.head),
                    self.http("PATCH", self.detail(target), {"sanitation_account_type": "barangay_sanidad"}, self.head),
                    self.http("PATCH", self.detail(target), {"is_sanitation_head": False}, self.head),
                    self.set_password(self.head, target),
                ):
                    self.assert_no_write(before, result, 403)

    def test_head_cannot_make_or_unmake_a_head(self):
        for target, value in ((self.office, True), (self.field, True), (self.head_two, False)):
            before = self.snapshot()
            self.assert_no_write(before, self.http("PATCH", self.detail(target), {"is_sanitation_head": value}, self.head), 403)
        before = self.snapshot()
        self.assert_no_write(before, self.http("POST", STAFF, {
            "first_name": "A", "last_name": "B", "username": "syn_x", "password": self.new_password,
            "sanitation_account_type": "office", "is_sanitation_head": True}, self.head), 403)

    def test_head_out_of_scope_targets_are_not_found(self):
        for target in (self.admin, self.tourism, self.establishment, self.resort):
            before = self.snapshot()
            self.assert_no_write(before, self.http("PATCH", self.detail(target), {"first_name": "X"}, self.head), 404)
            self.assert_no_write(before, self.set_password(self.head, target), 404)

    def test_head_cannot_manage_unclassified_accounts(self):
        before = self.snapshot()
        self.assert_no_write(before, self.http("PATCH", self.detail(self.unclassified), {"first_name": "X"}, self.head), 403)
        self.assert_no_write(before, self.set_password(self.head, self.unclassified), 403)

    # -- office (non-head) unchanged --------------------------------------------------------------

    def test_office_non_head_is_unchanged(self):
        status_code, rows, _ = self.http("GET", STAFF, actor=self.office)
        self.assertEqual({row["username"] for row in rows}, {"syn_field", "syn_grouped_field"})
        for target in (self.office_two, self.head, self.office):
            before = self.snapshot()
            self.assert_no_write(before, self.http("PATCH", self.detail(target), {"first_name": "X"}, self.office), 403)
            self.assert_no_write(before, self.set_password(self.office, target), 403)
        before = self.snapshot()
        self.assert_no_write(before, self.http("PATCH", self.detail(self.field), {"sanitation_account_type": "office"}, self.office), 400)
        self.assert_no_write(before, self.http("PATCH", self.detail(self.field), {"is_sanitation_head": True}, self.office), 403)
        self.assertEqual(self.http("PATCH", self.detail(self.field), {"first_name": "Still"}, self.office)[0], 200)

    def test_grouped_field_account_is_not_a_head(self):
        before = self.snapshot()
        self.assert_no_write(before, self.http("PATCH", self.detail(self.office), {"first_name": "X"}, self.grouped_field), 403)
        self.assert_no_write(before, self.set_password(self.grouped_field, self.office), 403)
        self.assert_no_write(before, self.http("GET", STAFF, actor=self.grouped_field), 403)

    # -- admin: the only one who makes or unmakes heads -------------------------------------------

    def test_admin_makes_and_unmakes_a_head(self):
        Group.objects.filter(name=HEAD_GROUP).delete()  # the first promotion creates the group
        status_code, body, _ = self.http("PATCH", self.detail(self.office), {"is_sanitation_head": True}, self.admin)
        self.assertEqual(status_code, 200, body)
        self.assertTrue(body["is_sanitation_head"])
        self.assertTrue(self.in_group(self.office))
        self.assertEqual(self.http("GET", f"{STAFF}access/", actor=self.office)[1]["access"], "head")
        self.assertEqual(Group.objects.get(name=HEAD_GROUP).permissions.count(), 0)
        status_code, body, _ = self.http("PATCH", self.detail(self.office), {"is_sanitation_head": False}, self.admin)
        self.assertEqual(status_code, 200, body)
        self.assertFalse(self.in_group(self.office))
        self.assertEqual(self.http("GET", f"{STAFF}access/", actor=self.office)[1]["access"], "manager")
        # A field account can become a head only by becoming office in the same request.
        before = self.snapshot()
        self.assert_no_write(before, self.http("PATCH", self.detail(self.field), {"is_sanitation_head": True}, self.admin), 400)
        self.assert_no_write(before, self.http("PATCH", self.detail(self.office_two), {
            "is_sanitation_head": True, "sanitation_account_type": "household_surveyor"}, self.admin), 400)
        self.assert_no_write(before, self.http("PATCH", self.detail(self.office_two), {"is_sanitation_head": "yes"}, self.admin), 400)
        status_code, body, _ = self.http("PATCH", self.detail(self.field), {
            "is_sanitation_head": True, "sanitation_account_type": "office"}, self.admin)
        self.assertEqual(status_code, 200, body)
        self.assertTrue(self.in_group(self.field))
        # Admin may create a head directly (office only).
        status_code, body, _ = self.http("POST", STAFF, {
            "first_name": "New", "last_name": "Head", "username": "syn_new_head", "password": self.new_password,
            "sanitation_account_type": "office", "is_sanitation_head": True}, self.admin)
        self.assertEqual(status_code, 201, body)
        self.assertTrue(body["is_sanitation_head"])
        self.assertFalse(User.objects.get(username="syn_new_head").is_staff)
        labels = self.labels()
        self.assertIn("Made Olga Office (syn_office) a sanitation head", labels)
        self.assertIn("Removed Olga Office (syn_office) as sanitation head", labels)
        self.assertIn("Made Fe Field (syn_field) a sanitation head", labels)
        self.assertIn("Made New Head (syn_new_head) a sanitation head", labels)
        self.assertFalse(any(self.new_password in label for label in labels))

    def test_leaving_office_or_deactivation_removes_head_in_the_same_request(self):
        status_code, body, _ = self.http("PATCH", self.detail(self.head), {"sanitation_account_type": "barangay_sanidad"}, self.admin)
        self.assertEqual(status_code, 200, body)
        self.assertFalse(self.in_group(self.head))
        self.assertFalse(body["is_sanitation_head"])
        self.assertIn("Removed Hana Head (syn_head) as sanitation head", self.labels())
        status_code, body, _ = self.http("PATCH", self.detail(self.head_two), {"is_active": False}, self.admin)
        self.assertEqual(status_code, 200, body)
        self.assertFalse(self.in_group(self.head_two))
        # Re-activating does not restore head.
        self.assertEqual(self.http("PATCH", self.detail(self.head_two), {"is_active": True}, self.admin)[0], 200)
        self.assertFalse(self.in_group(self.head_two))

    def test_a_failed_write_keeps_the_head_membership(self):
        # An email conflict fails the request; nothing (including the group removal) is written.
        User.objects.filter(pk=self.field.pk).update(email="dup@example.invalid")
        before = self.snapshot()
        self.assert_no_write(before, self.http("PATCH", self.detail(self.head), {
            "sanitation_account_type": "barangay_sanidad", "email": "dup@example.invalid"}, self.admin), 400)
        self.assertTrue(self.in_group(self.head))


@override_settings(USE_SEED_DATA=False)
class HeadGroupCreationTests(HeadFixture, TestCase):
    def test_get_or_create_survives_a_concurrent_creator(self):
        from django.db.models.query import QuerySet
        from api.services import staff_accounts

        # Another request created the group after this one looked: the lookup misses,
        # the insert hits the unique name (a real IntegrityError) inside a savepoint,
        # and the winner's row is returned.
        winner = Group.objects.create(name=HEAD_GROUP)
        with transaction.atomic():
            with patch.object(QuerySet, "first", return_value=None) as missed:
                group = staff_accounts.head_group()
            self.assertEqual(missed.call_count, 1)
            self.assertEqual(group.pk, winner.pk)
            self.assertEqual(Group.objects.filter(name=HEAD_GROUP).count(), 1)
            Group.objects.count()  # the outer transaction is still usable

    def test_get_or_create_creates_the_group_once(self):
        from api.services import staff_accounts

        first = staff_accounts.head_group()
        self.assertEqual(staff_accounts.head_group().pk, first.pk)
        self.assertEqual((first.name, first.permissions.count()), (HEAD_GROUP, 0))


@skipUnless(apps.is_installed("django.contrib.admin"), "Requires django.contrib.admin")
@override_settings(USE_SEED_DATA=False)
class DjangoAdminCannotChangeMembershipTests(HeadFixture, TestCase):
    """Sanitation accounts, heads included, with is_staff=True reach the admin site
    but hold no auth.change_user / auth.change_group (or any other) permission."""

    def setUp(self):
        self.build()
        User.objects.filter(profile__role=ROLE_SANITATION).update(is_staff=True)

    def test_no_sanitation_account_holds_any_permission(self):
        for user in User.objects.filter(profile__role=ROLE_SANITATION):
            user = User.objects.get(pk=user.pk)
            self.assertFalse(user.is_superuser)
            for perm in ("auth.change_user", "auth.change_group", "auth.add_group", "auth.delete_group",
                         "auth.add_user", "auth.view_user", "api.change_userprofile"):
                self.assertFalse(user.has_perm(perm), (user.username, perm))
            self.assertEqual(user.get_all_permissions(), set())
        self.assertEqual(Group.objects.get(name=HEAD_GROUP).permissions.count(), 0)
        self.assertFalse(Permission.objects.filter(group__name=HEAD_GROUP).exists())

    def test_admin_site_refuses_user_group_and_profile_changes(self):
        target = self.office
        for actor in (self.head, self.office, self.field):
            with self.subTest(actor=actor.username):
                self.client.force_login(actor)
                before = self.snapshot()
                head_group = Group.objects.get(name=HEAD_GROUP)
                for url in (f"/admin/auth/user/{target.pk}/change/", "/admin/auth/group/add/",
                            f"/admin/auth/group/{head_group.pk}/change/", f"/admin/api/userprofile/{target.profile.pk}/change/",
                            "/admin/auth/user/add/"):
                    self.assertEqual(self.client.get(url).status_code, 403, url)
                self.assertEqual(self.client.post(f"/admin/auth/user/{target.pk}/change/", {
                    "username": target.username, "groups": [head_group.pk], "is_superuser": "on"}).status_code, 403)
                self.assertEqual(self.client.post(f"/admin/auth/group/{head_group.pk}/change/", {
                    "name": HEAD_GROUP, "permissions": []}).status_code, 403)
                self.assertEqual(self.client.post("/admin/auth/group/add/", {"name": "Other"}).status_code, 403)
                self.assertEqual(self.snapshot(), before)
                self.client.logout()


@skipUnless(connection.vendor == "postgresql", "Requires an owned, disposable PostgreSQL")
@override_settings(USE_SEED_DATA=False, ROOT_URLCONF="api.test_sanitation_head")
class HeadDemotionRacePostgresTests(HeadFixture, TransactionTestCase):
    """Admin demotes (or deactivates) a head while the head's request is in flight:
    the head request waits on the head's row lock and, once the demotion commits,
    is decided on the new state, so no head-only write lands.

    The runner's views keep DRF's import-time authentication classes, so requests
    are force-authenticated with a user object loaded BEFORE the demotion (the
    stale state a real in-flight request carries); the views re-read everything
    under the lock."""

    def setUp(self):
        self.build()

    def api(self, actor):
        client = APIClient()
        client.force_authenticate(user=User.objects.get(pk=actor.pk))
        return client

    @staticmethod
    def in_thread(work):
        try:
            return work()
        finally:
            connections.close_all()

    def wait_for_waiters(self, count):
        deadline = time.monotonic() + 15
        waiting = -1
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                               "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'")
                waiting = cursor.fetchone()[0]
            if waiting >= count:
                break
            time.sleep(0.05)
        self.assertEqual(waiting, count)

    def head_jobs(self):
        def job(method, url, body):
            def prepare():
                client = self.api(self.head)
                return lambda: getattr(client, method)(url, body, format="json").status_code
            return prepare

        office = f"{STAFF}{self.office.pk}/"
        return {
            "edit office": job("patch", office, {"first_name": "Late"}),
            "deactivate office": job("patch", office, {"is_active": False}),
            "reclassify office": job("patch", office, {"sanitation_account_type": "barangay_sanidad"}),
            "office password": job("post", f"{office}set-password/", {
                "new_password": self.new_password, "confirm_password": self.new_password,
                "current_password": self.password}),
            "create office": job("post", STAFF, {
                "first_name": "Late", "last_name": "Office", "username": "syn_late", "password": self.new_password,
                "sanitation_account_type": "office"}),
        }

    def office_state(self):
        return (list(User.objects.filter(pk=self.office.pk).values()),
                list(UserProfile.objects.filter(user=self.office).values()),
                list(Token.objects.filter(user=self.office).values_list("key", flat=True)),
                User.objects.filter(username="syn_late").exists())

    def race(self, demote, job):
        from api.services import staff_accounts

        job = job()  # clients (and their user objects) are made before the demotion
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                target = User.objects.select_for_update().get(pk=self.head.pk)
                demote(staff_accounts, target)
                future = pool.submit(self.in_thread, job)
                self.wait_for_waiters(1)  # the head request is blocked on the head's row
            return future.result(timeout=30)

    def test_demotion_committed_first_wins_for_every_head_write(self):
        for name, job in self.head_jobs().items():
            with self.subTest(name):
                self.head.groups.add(Group.objects.get(name=HEAD_GROUP))
                before = self.office_state()
                result = self.race(lambda svc, target: svc.remove_head(target), job)
                self.assertIn(result, (403, 400), name)
                self.assertEqual(self.office_state(), before, name)
                self.assertFalse(self.in_group(self.head))

    def test_deactivation_committed_first_wins(self):
        def deactivate(svc, target):
            target.is_active = False
            target.save(update_fields=["is_active"])
            svc.remove_head(target)

        before = self.office_state()
        result = self.race(deactivate, self.head_jobs()["edit office"])
        self.assertIn(result, (401, 403))
        self.assertEqual(self.office_state(), before)

    def test_a_real_demotion_request_waits_for_an_in_flight_head_request(self):
        # The head request holds the head's row; the admin's demotion waits, then applies.
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=self.head.pk)
                admin = self.api(self.admin)
                future = pool.submit(self.in_thread, lambda: admin.patch(
                    f"{STAFF}{self.head.pk}/", {"is_sanitation_head": False}, format="json").status_code)
                self.wait_for_waiters(1)
                self.assertTrue(self.in_group(self.head))
            self.assertEqual(future.result(timeout=30), 200)
        self.assertFalse(self.in_group(self.head))
