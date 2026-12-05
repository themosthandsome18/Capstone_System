"""Field accounts receive notifications (owner decision before the defense; no migration).

- Community report submitted -> Sanitation management + ALL field types (barangay_sanidad,
  establishment_inspector, household_surveyor).
- Establishment created -> management + establishment_inspector.
- Every other event unchanged (management only; staff-account events admin + head only).
- Never the actor, never an inactive account, never an unclassified account.
- A field account lists, marks read and marks all read ONLY its own notifications.
Real loopback HTTP, synthetic data only.
"""
import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import Group, User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import Barangay, Notification, SanitaryBusinessType, SanitaryEstablishment, UserProfile
from api.services.staff_accounts import HEAD_GROUP_NAME

FIELD = ("barangay_sanidad", "establishment_inspector", "household_surveyor")
MANAGEMENT = {"admin", "head", "office"}
REPORT = {"category": "Contaminated Water Source", "barangay": "Daungan", "location_address": "Synthetic corner",
          "complainant_name": "Reporter Secretname", "contact_number": "09170000123",
          "description": "Synthetic description"}


@override_settings(USE_SEED_DATA=False)
class FieldRecipientsHTTPTests(LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        caches["throttle"].clear()
        Barangay.objects.get_or_create(name="Daungan")
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic field type", inspection_frequency="Annual")
        self.users, self.tokens = {}, {}
        rows = [("admin", "admin", ""), ("head", "sanitation", "office"), ("office", "sanitation", "office"),
                ("unclassified", "sanitation", ""), ("tourism", "tourism", ""),
                ("inactive_field", "sanitation", "barangay_sanidad")]
        rows += [(kind, "sanitation", kind) for kind in FIELD]
        rows += [("inspector_two", "sanitation", "establishment_inspector")]
        for name, role, kind in rows:
            user = User.objects.create_user(f"syn_fr_{name}", first_name=name.title(), last_name="Synthetic")
            UserProfile.objects.update_or_create(user=user, defaults={"role": role, "sanitation_account_type": kind})
            self.users[name] = user
            self.tokens[name] = Token.objects.create(user=user).key
        self.users["head"].groups.add(Group.objects.get_or_create(name=HEAD_GROUP_NAME)[0])
        User.objects.filter(pk=self.users["inactive_field"].pk).update(is_active=False)

    def http(self, method, path, body=None, user=None):
        headers = {"Content-Type": "application/json"}
        if user:
            headers["Authorization"] = "Token " + self.tokens[user]
        request = Request(self.live_server_url + path, method=method, headers=headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)

    def recipients(self, related_model, **extra):
        by_pk = {user.pk: name for name, user in self.users.items()}
        rows = Notification.objects.filter(module="sanitation", related_model=related_model, **extra)
        return sorted(by_pk[pk] for pk in rows.values_list("recipient_user_id", flat=True))

    def test_a_community_report_reaches_management_and_every_field_type(self):
        status, body = self.http("POST", "/api/mobile/sanitation/reports/", REPORT)
        self.assertEqual(status, 201, body)
        self.assertEqual(self.recipients("SanitaryComplaint"), sorted(MANAGEMENT | set(FIELD) | {"inspector_two"}))
        for notice in Notification.objects.filter(related_model="SanitaryComplaint"):
            self.assertNotIn("Reporter Secretname", notice.message)
            self.assertNotIn("09170000123", notice.message)
            self.assertNotIn("Synthetic description", notice.message)

    def test_a_field_account_reporting_from_the_web_is_not_told_about_its_own_report(self):
        status, body = self.http("POST", "/api/sanitation/complaints/", {
            "category": "Other Sanitation Concern", "barangay": "Daungan", "description": "x",
            "reported_date": "2026-12-05", "priority": "medium", "status": "pending"}, user="office")
        self.assertEqual(status, 201, body)
        self.assertEqual(self.recipients("SanitaryComplaint"),
                         sorted((MANAGEMENT - {"office"}) | set(FIELD) | {"inspector_two"}))

    def test_a_new_establishment_reaches_management_and_establishment_inspectors_only(self):
        status, body = self.http("POST", "/api/sanitation/establishments/", {
            "business_name": "Synthetic Field Cafe", "owner_name": "Owner", "business_type": self.kind.pk,
            "address": "Synthetic", "barangay": "Daungan"}, user="office")
        self.assertEqual(status, 201, body)
        self.assertEqual(self.recipients("SanitaryEstablishment", related_object_id=str(body["id"])),
                         ["admin", "establishment_inspector", "head", "inspector_two"])

    def test_other_events_stay_management_only(self):
        record = SanitaryEstablishment.objects.create(
            business_name="Synthetic Archive Target", owner_name="Owner", business_type=self.kind, permit_size="sp",
            barangay="Daungan", address="Synthetic")
        status, body = self.http("POST", f"/api/sanitation/establishments/{record.pk}/archive/", {}, user="head")
        self.assertEqual(status, 200, body)
        self.assertEqual(self.recipients("SanitaryEstablishment", title="Establishment archived"), ["admin", "office"])
        status, body = self.http("POST", "/api/mobile/sanitation/household-surveys/", {
            "household_head": "Head", "barangay": "Daungan", "toilet_type": "water_sealed",
            "septic_tank_type": "vault_sealed", "water_level": "level_3", "waste_disposal": "collected"},
            user="household_surveyor")
        self.assertEqual(status, 201, body)
        self.assertEqual(self.recipients("HouseholdSurveyDay"), sorted(MANAGEMENT))
        for name in ("unclassified", "tourism", "inactive_field"):
            self.assertFalse(Notification.objects.filter(recipient_user=self.users[name]).exists(), name)

    def test_a_field_account_reads_and_marks_only_its_own_notifications(self):
        self.assertEqual(self.http("POST", "/api/mobile/sanitation/reports/", REPORT)[0], 201)
        status, body = self.http("GET", "/api/notifications/?module=sanitation&limit=30", user="barangay_sanidad")
        self.assertEqual(status, 200, body)
        own = Notification.objects.get(recipient_user=self.users["barangay_sanidad"])
        self.assertEqual(([item["id"] for item in body["results"]], body["module_unread_count"]), ([own.pk], 1))
        other = Notification.objects.get(recipient_user=self.users["household_surveyor"])
        self.assertEqual(self.http("PATCH", f"/api/notifications/{other.pk}/read/", user="barangay_sanidad")[0], 404)
        self.assertFalse(Notification.objects.get(pk=other.pk).is_read)
        status, body = self.http("PATCH", f"/api/notifications/{own.pk}/read/", user="barangay_sanidad")
        self.assertEqual((status, body["is_read"]), (200, True))
        self.assertEqual(self.http("POST", "/api/mobile/sanitation/reports/",
                                   {**REPORT, "contact_number": "09170000124"})[0], 201)
        status, body = self.http("POST", "/api/notifications/mark-all-read/?module=sanitation", user="barangay_sanidad")
        self.assertEqual((status, body["count"]), (200, 1))
        self.assertEqual(Notification.objects.filter(recipient_user=self.users["household_surveyor"], is_read=False).count(), 2)
        status, body = self.http("GET", "/api/notifications/?module=sanitation", user="unclassified")
        self.assertEqual((status, body["unread_count"], body["results"]), (200, 0, []))
        self.assertEqual(self.http("GET", "/api/notifications/?module=tourism", user="barangay_sanidad")[0], 403)
