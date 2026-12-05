"""SAN-28 B3: the read-only current requirement state and the shared catalogue function."""
import importlib.util
from datetime import datetime, timedelta, timezone as dt_timezone

from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    ActivityLog, SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryRequirement, UserProfile,
)

T0 = datetime(2026, 3, 10, 2, 0, tzinfo=dt_timezone.utc)
RESPONSE_KEYS = {"establishment_id", "base_inspection_id", "base_inspection_date",
                 "zero_requirements", "requirements"}
ITEM_KEYS = {"requirement_id", "name", "is_complied", "from_base", "note"}


def state_url(establishment_id):
    return f"/api/sanitation/establishments/{establishment_id}/requirement-state/"


class Fixture:
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic state type")
        # Not alphabetical: catalogue order is id order.
        self.c = self.requirement("Charlie")
        self.a = self.requirement("Alpha")
        self.b = self.requirement("Bravo")
        self.large = self.requirement("Large only", size="large")
        self.record = self.establishment(self.kind)
        self.staff, self.client = self.account("sanitation")

    def requirement(self, name, size="sp", kind=None, **values):
        return SanitaryRequirement.objects.create(
            business_type=kind or self.kind, permit_size=size, requirement_name=name, **values)

    def establishment(self, kind, size="sp"):
        return SanitaryEstablishment.objects.create(
            business_name="Synthetic " + kind.name, owner_name="Synthetic Owner",
            business_type=kind, permit_size=size, barangay="Daungan", address="Synthetic")

    def account(self, role=None):
        user = User.objects.create_user(f"state_{role or 'no_profile'}")
        if role:
            UserProfile.objects.update_or_create(user=user, defaults={"role": role})
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        return user, client

    def inspection(self, rows, day="2026-03-10", record=None, **values):
        values = {"inspector_name": "Stored inspector", "status_after_inspection": "for_completion",
                  **values}
        inspection = SanitaryInspection.objects.create(
            establishment=record or self.record, inspection_date=day, **values)
        for name, complied in rows:
            inspection.checklist_items.create(requirement_name=name, is_complied=complied)
        return inspection

    def state(self, record=None, client=None):
        response = (client or self.client).get(state_url((record or self.record).pk))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def merged(self, record=None):
        return [(row["name"], row["is_complied"], row["from_base"])
                for row in self.state(record)["requirements"]]


@override_settings(USE_SEED_DATA=False)
class RequirementStateTests(Fixture, TestCase):
    def test_without_a_finalized_inspection_everything_is_unchecked(self):
        self.assertEqual(self.state(), {
            "establishment_id": self.record.pk, "base_inspection_id": None,
            "base_inspection_date": None, "zero_requirements": False,
            "requirements": [
                {"requirement_id": row.pk, "name": row.requirement_name,
                 "is_complied": False, "from_base": False, "note": None}
                for row in (self.c, self.a, self.b)],
        })

    def test_a_draft_alone_is_not_a_base(self):
        self.inspection([("Alpha", True)], is_draft=True)
        self.assertIsNone(self.state()["base_inspection_id"])
        self.assertEqual(self.merged(),
                         [("Charlie", False, False), ("Alpha", False, False), ("Bravo", False, False)])

    def test_a_newer_draft_is_ignored(self):
        final = self.inspection([("Alpha", True)], day="2026-03-01")
        self.inspection([("Bravo", True)], day="2026-03-20", is_draft=True)
        self.assertEqual(self.state()["base_inspection_id"], final.pk)
        self.assertEqual(self.merged(),
                         [("Charlie", False, False), ("Alpha", True, True), ("Bravo", False, False)])

    def test_finalized_ticks_are_reflected_in_catalogue_order(self):
        base = self.inspection([("Bravo", True), ("Alpha", False), ("Charlie", True)])
        state = self.state()
        self.assertEqual((state["base_inspection_id"], state["base_inspection_date"]),
                         (base.pk, "2026-03-10"))
        self.assertEqual([row["requirement_id"] for row in state["requirements"]],
                         [self.c.pk, self.a.pk, self.b.pk])
        self.assertEqual(self.merged(),
                         [("Charlie", True, True), ("Alpha", False, True), ("Bravo", True, True)])

    def test_same_date_the_later_finalization_wins_over_the_higher_id(self):
        later = self.inspection([("Alpha", True)])
        earlier = self.inspection([("Bravo", True)])
        for inspection, when in ((later, T0 + timedelta(hours=2)), (earlier, T0)):
            SanitaryInspection.objects.filter(pk=inspection.pk).update(finalized_at=when, created_at=T0)
        self.assertEqual(self.state()["base_inspection_id"], later.pk)
        self.assertEqual(self.merged(),
                         [("Charlie", False, False), ("Alpha", True, True), ("Bravo", False, False)])

    def test_the_latest_date_wins_over_later_finalization(self):
        newer = self.inspection([("Alpha", True)], day="2026-03-10", finalized_at=T0)
        self.inspection([("Bravo", True)], day="2026-03-01", finalized_at=T0 + timedelta(days=5))
        self.assertEqual(self.state()["base_inspection_id"], newer.pk)

    def test_only_the_current_inspection_supplies_ticks(self):
        self.inspection([("Charlie", True)], day="2026-03-01")
        self.inspection([("Alpha", True)], day="2026-03-10")
        self.assertEqual(self.merged(),
                         [("Charlie", False, False), ("Alpha", True, True), ("Bravo", False, False)])

    def test_a_current_inspection_without_rows_is_still_the_base(self):
        base = self.inspection([])
        self.assertEqual(self.state()["base_inspection_id"], base.pk)
        self.assertEqual(self.merged(),
                         [("Charlie", False, False), ("Alpha", False, False), ("Bravo", False, False)])

    def test_a_new_requirement_is_unchecked_and_not_from_the_base(self):
        self.inspection([("Charlie", True), ("Alpha", True), ("Bravo", True)])
        self.requirement("Delta")
        self.assertEqual(self.merged()[-1], ("Delta", False, False))

    def test_a_retired_requirement_is_omitted(self):
        self.inspection([("Alpha", True), ("Bravo", True)])
        self.b.delete()
        self.assertEqual(self.merged(), [("Charlie", False, False), ("Alpha", True, True)])

    def test_optional_requirements_are_included(self):
        self.requirement("Optional", is_required=False)
        self.assertEqual(self.merged()[-1], ("Optional", False, False))

    def test_only_the_permit_size_list_applies(self):
        large = self.establishment(self.kind, size="large")
        self.assertNotIn("Large only", [name for name, _, _ in self.merged()])
        self.assertEqual(self.merged(large), [("Large only", False, False)])

    def test_there_is_no_fallback_to_the_other_size(self):
        kind = SanitaryBusinessType.objects.create(name="Synthetic large list only")
        self.requirement("Other size", size="large", kind=kind)
        state = self.state(self.establishment(kind))
        self.assertTrue(state["zero_requirements"])
        self.assertEqual(state["requirements"], [])

    def test_names_match_case_sensitively(self):
        self.inspection([("alpha", True)])
        self.assertEqual(self.merged()[1], ("Alpha", False, False))

    def test_names_match_after_trimming_only(self):
        self.requirement(" Padded ")
        self.requirement("Two  spaces")
        self.inspection([("Padded", True), ("Two spaces", True), ("  Alpha ", True)])
        merged = self.merged()
        self.assertEqual(merged[1], ("Alpha", True, True))
        self.assertEqual(merged[3:], [(" Padded ", True, True), ("Two  spaces", False, False)])

    def test_same_names_after_trimming_keep_their_multiplicity(self):
        self.requirement(" Alpha ")
        self.inspection([("Alpha", True)])
        self.assertEqual(self.merged(), [
            ("Charlie", False, False), ("Alpha", True, True), ("Bravo", False, False),
            (" Alpha ", False, False)])

    def test_repeated_base_names_pair_in_saved_row_order(self):
        self.requirement(" Alpha ")
        self.inspection([("Alpha", False), ("Alpha", True), ("Alpha", True)])
        self.assertEqual(self.merged(), [
            ("Charlie", False, False), ("Alpha", False, True), ("Bravo", False, False),
            (" Alpha ", True, True)])

    def test_zero_requirement_type(self):
        record = self.establishment(SanitaryBusinessType.objects.create(name="Synthetic empty type"))
        self.assertEqual(self.state(record), {
            "establishment_id": record.pk, "base_inspection_id": None,
            "base_inspection_date": None, "zero_requirements": True, "requirements": []})

    def test_zero_requirements_still_reports_the_base(self):
        record = self.establishment(SanitaryBusinessType.objects.create(name="Synthetic emptied type"))
        base = self.inspection([("Retired", True)], record=record)
        state = self.state(record)
        self.assertEqual((state["base_inspection_id"], state["zero_requirements"], state["requirements"]),
                         (base.pk, True, []))

    def test_establishments_are_kept_apart(self):
        other = self.establishment(self.kind)
        self.inspection([("Alpha", True)], record=other)
        self.assertIsNone(self.state()["base_inspection_id"])
        self.assertEqual(self.merged()[1], ("Alpha", False, False))

    def test_nothing_private_is_returned_or_carried_over(self):
        base = self.inspection(
            [], inspector_name="SECRET-INSPECTOR", findings="SECRET-FINDINGS", remarks="SECRET-REMARKS",
            photo_documentation="SECRET-PHOTO", finalized_at=timezone.now())
        base.checklist_items.create(requirement_name="Alpha", is_complied=True, notes="SECRET-NOTE")
        # No portal-notes cutoff configured: the requirement note stays private too.
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=""):
            state = self.state()
        self.assertEqual(set(state), RESPONSE_KEYS)
        for row in state["requirements"]:
            self.assertEqual(set(row), ITEM_KEYS)
        self.assertNotIn("SECRET-", str(state))
        # A source finalized at or after the cutoff passes on its requirement note, and only that.
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM="2000-01-01T00:00:00+08:00"):
            state = self.state()
        self.assertEqual([row["note"] for row in state["requirements"]], [None, "SECRET-NOTE", None])
        self.assertEqual(str(state).count("SECRET-"), 1)

    def test_the_returned_list_can_be_submitted_and_becomes_the_next_state(self):
        items = [{"requirement_name": row["name"], "is_complied": row["name"] != "Bravo"}
                 for row in self.state()["requirements"]]
        for url in ("/api/sanitation/inspections/", "/api/mobile/sanitation/inspections/"):
            with self.subTest(url=url):
                response = self.client.post(url, {
                    "establishment": self.record.pk,
                    "inspection_date": timezone.localdate().isoformat(),
                    "status_after_inspection": "for_completion", "is_draft": False,
                    "checklist_items": items,
                }, format="json")
                self.assertEqual(response.status_code, 201, response.data)
                self.assertEqual(self.state()["base_inspection_id"], response.data["id"])
                self.assertEqual(self.merged(),
                                 [("Charlie", True, True), ("Alpha", True, True), ("Bravo", False, True)])


@override_settings(USE_SEED_DATA=False)
class RequirementStateAccessTests(Fixture, TestCase):
    def test_sanitation_and_admin_are_allowed(self):
        self.assertEqual(self.state()["establishment_id"], self.record.pk)
        _, admin = self.account("admin")
        self.assertEqual(self.state(client=admin)["establishment_id"], self.record.pk)

    def test_other_roles_are_forbidden(self):
        for role in ("tourism", "establishment", "resort", "tourist", None):
            with self.subTest(role=role):
                _, client = self.account(role)
                self.assertEqual(client.get(state_url(self.record.pk)).status_code, 403)

    def test_other_roles_cannot_probe_for_existing_ids(self):
        _, client = self.account("tourism")
        self.assertEqual(client.get(state_url(999999)).status_code, 403)

    def test_anonymous_is_401(self):
        self.assertEqual(APIClient().get(state_url(self.record.pk)).status_code, 401)

    def test_an_expired_token_is_401(self):
        Token.objects.filter(user=self.staff).update(created=timezone.now() - timedelta(hours=25))
        self.assertEqual(self.client.get(state_url(self.record.pk)).status_code, 401)

    def test_unknown_establishment_is_404(self):
        response = self.client.get(state_url(999999))
        self.assertEqual(response.status_code, 404)
        self.assertIn(b"SanitaryEstablishment", response.content)

    def test_only_get_is_allowed(self):
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(state_url(self.record.pk), {}, format="json")
                self.assertEqual(response.status_code, 405)

    @override_settings(LOGIN_CLIENT_IP_MODE="direct", LOGIN_LOCAL_TEST_MODE=True)
    def test_the_token_the_mobile_staff_app_gets_at_login_works(self):
        self.staff.set_password("Synthetic-state-pass-28")
        self.staff.save()
        client = APIClient()
        login = client.post(
            "/api/auth/login/",
            {"username": self.staff.username, "password": "Synthetic-state-pass-28"}, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        client.credentials(HTTP_AUTHORIZATION="Token " + login.data["token"])
        self.assertEqual(client.get("/api/mobile/sanitation/staff-bootstrap/").status_code, 200)
        self.assertEqual(self.state(client=client)["establishment_id"], self.record.pk)


@override_settings(USE_SEED_DATA=False)
class RequirementStateReadOnlyTests(Fixture, TestCase):
    @staticmethod
    def database():
        return {model._meta.label: list(model._base_manager.order_by("pk").values())
                for model in apps.get_models()}

    @override_settings(USE_SEED_DATA=True)
    def test_it_writes_nothing_and_never_seeds(self):
        self.inspection([("Alpha", True)])
        _, admin = self.account("admin")
        for client in (self.client, admin):
            before = self.database()
            with CaptureQueriesContext(connection) as queries:
                self.state(client=client)
            for query in queries.captured_queries:
                self.assertTrue(query["sql"].lstrip().upper().startswith("SELECT"), query["sql"])
            self.assertEqual(self.database(), before)
        self.assertEqual(ActivityLog.objects.count(), 0)

    def test_six_queries_however_much_data_there_is(self):
        self.inspection([("Alpha", True)])
        # Token and user, role, establishment, current inspection, its rows, catalogue.
        with self.assertNumQueries(6):
            self.state()
        names = [f"Extra {index}" for index in range(40)]
        for name in names:
            self.requirement(name)
        for day in range(11, 21):
            self.inspection([(name, True) for name in names], day=f"2026-03-{day}")
        with self.assertNumQueries(6):
            self.assertEqual(len(self.state()["requirements"]), 43)

    def test_five_queries_without_a_base(self):
        with self.assertNumQueries(5):
            self.state()


@override_settings(USE_SEED_DATA=False)
class SharedCatalogueTests(Fixture, TestCase):
    def catalogue(self):
        self.assertIsNotNone(importlib.util.find_spec("api.services.requirements"),
                             "The shared catalogue module is missing")
        from api.services.requirements import current_requirement_catalogue

        return current_requirement_catalogue

    def test_type_and_size_only_in_catalogue_order(self):
        other = SanitaryBusinessType.objects.create(name="Synthetic another type")
        self.requirement("Another type", kind=other)
        self.assertEqual(list(self.catalogue()(self.record)), [self.c, self.a, self.b])

    def test_it_is_one_query_and_lazy(self):
        function = self.catalogue()
        with self.assertNumQueries(0):
            rows = function(self.record)
        with self.assertNumQueries(1):
            list(rows)
