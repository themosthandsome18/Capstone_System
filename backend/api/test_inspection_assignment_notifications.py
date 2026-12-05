"""Assigned inspections notify ONLY the assigned inspector (owner request before the defense; no migration).

The schedule of a community report ("Community Concerns & Inspection Schedules") keeps its inspector
as a display name (SanitaryComplaint.assigned_inspector, chosen from GET /api/sanitation/inspectors/).
When a report is created with an inspector, or its inspector changes, the account behind that name is
told: "You have been assigned: <establishment or report> — <date>", with related_model
SanitaryComplaint / related_object_id so the app can open it. The account is the active sanitation or
admin account the picker listed with exactly that name (the picker's id, when sent, settles a name two
accounts share); nobody is told when the name matches no active account or more than one. Never the
actor; never anybody else. Real loopback HTTP, synthetic data only.
"""
import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import Barangay, Notification, SanitaryBusinessType, SanitaryComplaint, SanitaryEstablishment, UserProfile

BASE = "/api/sanitation/complaints/"


@override_settings(USE_SEED_DATA=False)
class InspectionAssignmentHTTPTests(LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        caches["throttle"].clear()
        Barangay.objects.get_or_create(name="Daungan")
        self.users, self.tokens = {}, {}
        for key, first, last, role, kind in (
                ("office", "Olive", "Office", "sanitation", "office"),
                ("ivy", "Ivy", "Inspector", "sanitation", "establishment_inspector"),
                ("ben", "Ben", "Sanidad", "sanitation", "barangay_sanidad"),
                ("carl", "Carl", "Inactive", "sanitation", "establishment_inspector"),
                ("twin_a", "Sam", "Twin", "sanitation", "household_surveyor"),
                ("twin_b", "Sam", "Twin", "sanitation", "establishment_inspector"),
                ("admin", "Ada", "Admin", "admin", ""),
                ("tourism", "Tess", "Tourism", "tourism", "")):
            user = User.objects.create_user(f"syn_asg_{key}", first_name=first, last_name=last)
            UserProfile.objects.update_or_create(user=user, defaults={"role": role, "sanitation_account_type": kind})
            self.users[key] = user
            self.tokens[key] = Token.objects.create(user=user).key
        User.objects.filter(pk=self.users["carl"].pk).update(is_active=False)
        kind = SanitaryBusinessType.objects.create(name="Synthetic assignment type", inspection_frequency="Annual")
        self.establishment = SanitaryEstablishment.objects.create(
            business_name="Kapehan sa Bayan", owner_name="Owner", business_type=kind, permit_size="sp",
            barangay="Daungan", address="Synthetic St")

    def http(self, method, path, body=None, user="office"):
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

    def report(self, **extra):
        body = {"category": "Contaminated Water Source", "barangay": "Daungan", "description": "Synthetic description",
                "complainant_name": "Reporter Secretname", "contact_number": "09170000123",
                "reported_date": "2026-12-05", "priority": "high", "status": "pending", **extra}
        status, data = self.http("POST", BASE, body)
        self.assertEqual(status, 201, data)
        return data["id"]

    def assigned(self, **extra):
        return Notification.objects.filter(module="sanitation", related_model="SanitaryComplaint",
                                           title="Inspection assigned", **extra)

    def told(self, complaint_id):
        by_pk = {user.pk: key for key, user in self.users.items()}
        return sorted(by_pk[pk] for pk in self.assigned(related_object_id=str(complaint_id))
                      .values_list("recipient_user_id", flat=True))

    def test_creating_a_scheduled_report_tells_only_the_assigned_inspector(self):
        pk = self.report(assigned_inspector="Ivy Inspector", inspection_scheduled_date="2026-12-08",
                         inspection_scheduled_time="09:30", establishment=self.establishment.pk)
        self.assertEqual(self.told(pk), ["ivy"])
        notice = self.assigned().get()
        self.assertEqual(notice.message, "You have been assigned: Kapehan sa Bayan — 8 Dec 2026, 9:30 AM")
        self.assertEqual((notice.related_model, notice.related_object_id), ("SanitaryComplaint", str(pk)))
        for secret in ("Reporter Secretname", "09170000123", "Synthetic description"):
            self.assertNotIn(secret, notice.message)
        # The inspector sees it in their own list.
        status, body = self.http("GET", "/api/notifications/?module=sanitation", user="ivy")
        self.assertEqual([item["title"] for item in body["results"] if item["related_model"] == "SanitaryComplaint"
                          and item["title"] == "Inspection assigned"], ["Inspection assigned"])

    def test_a_report_without_an_establishment_is_named_by_its_id_and_category(self):
        pk = self.report(assigned_inspector="Ivy Inspector", inspection_scheduled_date="2026-12-09")
        complaint = SanitaryComplaint.objects.get(pk=pk)
        self.assertEqual(self.assigned().get().message,
                         f"You have been assigned: {complaint.complaint_id} Contaminated Water Source (Daungan) — 9 Dec 2026")

    def test_reassignment_tells_the_new_inspector_once(self):
        pk = self.report(assigned_inspector="Ivy Inspector", inspection_scheduled_date="2026-12-08")
        status, body = self.http("PATCH", f"{BASE}{pk}/", {"assigned_inspector": "Ben Sanidad"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.told(pk), ["ben", "ivy"])
        # Same inspector, new date: no new notice. Unassigned: nobody.
        self.http("PATCH", f"{BASE}{pk}/", {"inspection_scheduled_date": "2026-12-10"})
        self.http("PATCH", f"{BASE}{pk}/", {"assigned_inspector": ""})
        self.assertEqual(self.told(pk), ["ben", "ivy"])

    def test_inactive_unknown_ambiguous_and_self_assignments_tell_nobody(self):
        pk = self.report(assigned_inspector="Carl Inactive", inspection_scheduled_date="2026-12-08")
        self.http("PATCH", f"{BASE}{pk}/", {"assigned_inspector": "Nobody Here"})
        self.http("PATCH", f"{BASE}{pk}/", {"assigned_inspector": "Sam Twin"})  # two active accounts share it
        self.http("PATCH", f"{BASE}{pk}/", {"assigned_inspector": "Olive Office"})  # the actor herself
        self.assertEqual(self.told(pk), [])
        # The picker's id settles a shared name (and must agree with the name).
        self.http("PATCH", f"{BASE}{pk}/", {"assigned_inspector": "Sam Twin", "assigned_inspector_id": self.users["twin_b"].pk})
        self.assertEqual(self.told(pk), ["twin_b"])
        self.http("PATCH", f"{BASE}{pk}/", {"assigned_inspector": "Ivy Inspector", "assigned_inspector_id": self.users["ben"].pk})
        self.assertEqual(self.told(pk), ["twin_b"])  # the id names somebody else: nobody is told
        for key in ("office", "admin", "tourism", "carl", "twin_a"):
            self.assertFalse(self.assigned(recipient_user=self.users[key]).exists(), key)

    def test_a_failed_notice_never_fails_the_save(self):
        from unittest.mock import patch
        with patch("api.services.notifications.Notification.objects.bulk_create", side_effect=RuntimeError("boom")):
            pk = self.report(assigned_inspector="Ivy Inspector", inspection_scheduled_date="2026-12-08")
        self.assertEqual(SanitaryComplaint.objects.get(pk=pk).assigned_inspector, "Ivy Inspector")
        self.assertFalse(self.assigned().exists())

    def test_the_staff_app_gets_the_schedule_and_the_establishment_of_an_assigned_report(self):
        pk = self.report(assigned_inspector="Ivy Inspector", inspection_scheduled_date="2026-12-08",
                         inspection_scheduled_time="09:30", inspection_schedule_note="Bring a test kit.",
                         establishment=self.establishment.pk)
        status, body = self.http("GET", "/api/mobile/sanitation/staff-bootstrap/", user="ivy")
        self.assertEqual(status, 200, body)
        [row] = [row for row in body["complaintData"]["rows"] if row["id"] == pk]
        self.assertEqual((row["establishment_name"], row["assigned_inspector"], row["inspection_scheduled_date"],
                          row["inspection_scheduled_time"], row["inspection_schedule_note"]),
                         ("Kapehan sa Bayan", "Ivy Inspector", "2026-12-08", "09:30", "Bring a test kit."))
