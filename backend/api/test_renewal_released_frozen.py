"""A released renewal is history: the first release renews the permit, nothing after it may."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import ActivityLog, SanitaryBusinessType, SanitaryEstablishment, SanitaryPermitRenewal, UserProfile
from .services.sanitation import add_one_year

LIST = "/api/sanitation/renewals/"
CODE = "renewal_released_read_only"
PERMIT_FIELDS = ("has_permit", "permit_number", "permit_issued_date", "permit_expiry_date", "permit_status")
HISTORY = "  Filed at the counter.\n[Payment Confirmed: OR#: SYN-1]  "


@override_settings(USE_SEED_DATA=False)
class Fixture(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("synthetic_freeze_staff")
        UserProfile.objects.create(user=user, role="sanitation")
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        self.today = timezone.localdate()
        kind = SanitaryBusinessType.objects.create(name="Synthetic freeze type")
        self.record = SanitaryEstablishment.objects.create(
            business_name="Synthetic freeze", owner_name="Synthetic owner", business_type=kind,
            barangay="Abo-abo", address="Synthetic address", has_permit=True, permit_number="SYN-SAN-1",
            permit_issued_date=date(2026, 1, 15), permit_expiry_date=date(2026, 12, 31),
            permit_status="active",
        )
        self.count = 0

    def renewal(self, stage="approved", permit_type="Sanitary Permit", expiry=None, number="SYN-SAN-1", **extra):
        self.count += 1
        return SanitaryPermitRenewal.objects.create(
            renewal_id=f"SYN-FREEZE-{self.count}", establishment=self.record, permit_number=number,
            permit_type=permit_type, expiration_date=expiry or self.today + timedelta(days=3), stage=stage,
            submitted_requirements=["Health Certificate", "Water Test"], remarks=HISTORY, **extra)

    def patch(self, renewal, payload):
        return self.client.patch(f"{LIST}{renewal.pk}/", payload, format="json")

    def release(self, renewal, payload=None):
        response = self.patch(renewal, payload or {"action": "mark_released"})
        self.assertEqual(response.status_code, 200, response.content)
        renewal.refresh_from_db()
        return renewal

    def permit(self):
        return SanitaryEstablishment.objects.values(*PERMIT_FIELDS).get(pk=self.record.pk)

    def suspend(self):
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(permit_status="suspended")

    def row(self, renewal):
        return SanitaryPermitRenewal.objects.values().get(pk=renewal.pk)

    def released_then_suspended(self):
        renewal = self.release(self.renewal())
        self.suspend()
        return renewal

    def assert_refused(self, renewal, payload):
        permit, row, audit = self.permit(), self.row(renewal), ActivityLog.objects.count()
        response = self.patch(renewal, payload)
        self.assertEqual(self.permit(), permit, "the establishment's permit changed")
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.data["code"], CODE)
        self.assertTrue(response.data["detail"])
        self.assertEqual(self.row(renewal), row, "the released renewal changed")
        self.assertEqual(ActivityLog.objects.count(), audit)


class FirstReleaseTests(Fixture):
    def assert_renewed(self, renewal):
        self.assertEqual(self.permit(), {
            "has_permit": True, "permit_number": renewal.permit_number, "permit_issued_date": self.today,
            "permit_expiry_date": add_one_year(max(renewal.expiration_date, self.today)),
            "permit_status": "active",
        })

    def test_every_way_into_released_renews_the_permit_as_before(self):
        for payload in ({"action": "mark_released"}, {"action": "advance_stage"}, {"stage": "released"}):
            for expiry in (self.today - timedelta(days=40), self.today + timedelta(days=40)):
                with self.subTest(payload=payload, expiry=expiry):
                    self.suspend()
                    renewal = self.release(self.renewal(expiry=expiry, number="SYN-NEW"), payload)
                    self.assertEqual((renewal.stage, renewal.progress, renewal.released_at),
                                     ("released", 100, self.today))
                    self.assert_renewed(renewal)

    def test_a_renewal_filed_as_released_renews_the_permit_as_before(self):
        response = self.client.post(LIST, {
            "establishment": self.record.pk, "permit_number": "SYN-FILED", "stage": "released",
            "expiration_date": (self.today + timedelta(days=10)).isoformat()}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assert_renewed(SanitaryPermitRenewal.objects.get(pk=response.data["id"]))


class ReleasedIsReadOnlyTests(Fixture):
    def test_unticking_a_box_cannot_lift_a_later_suspension(self):
        renewal = self.released_then_suspended()
        self.assert_refused(renewal, {"submitted_requirements": ["Health Certificate"]})
        self.assertEqual(self.permit()["permit_status"], "suspended")

    def test_clear_overdue_is_refused(self):
        renewal = self.released_then_suspended()
        for action in ("resolve_overdue", "extend_validity"):
            with self.subTest(action=action):
                self.assert_refused(renewal, {"action": action})

    def test_releasing_again_is_refused(self):
        renewal = self.released_then_suspended()
        for payload in ({"action": "mark_released"}, {"action": "advance_stage"}, {"stage": "released"}):
            with self.subTest(payload=payload):
                self.assert_refused(renewal, payload)

    def test_the_stage_and_the_recorded_release_cannot_change(self):
        renewal = self.released_then_suspended()
        for payload in (
            {"stage": "approved"}, {"stage": "lapsed"}, {"expiration_date": "2030-01-01"},
            {"permit_number": "SYN-OTHER"}, {"permit_type": "Health Permit"}, {"released_at": "2020-01-01"},
            {"payment_status": "paid"}, {"action": "something_else"}, {},
            {"remarks": HISTORY + "\nadded", "stage": "lapsed"},
        ):
            with self.subTest(payload=payload):
                self.assert_refused(renewal, payload)

    def test_remarks_can_be_added_to_without_touching_the_permit(self):
        renewal = self.released_then_suspended()
        permit = self.permit()
        added = HISTORY + "\nOwner collected the printed permit.  "
        response = self.patch(renewal, {"remarks": added})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.permit(), permit)
        renewal.refresh_from_db()
        self.assertEqual((renewal.remarks, renewal.stage), (added, "released"))

    def test_recorded_remarks_cannot_be_removed_or_rewritten(self):
        renewal = self.released_then_suspended()
        for remarks in ("", "Rewritten", HISTORY.strip(), HISTORY[:-10], None, ["x"]):
            with self.subTest(remarks=remarks):
                self.assert_refused(renewal, {"remarks": remarks})

    def test_an_inspection_note_edit_leaves_the_permit_alone(self):
        renewal = self.released_then_suspended()
        permit = self.permit()
        self.assertEqual(self.patch(renewal, {"inspection_status": "Reviewed"}).status_code, 200)
        self.assertEqual(self.permit(), permit)

    def test_payment_records_still_work_and_leave_the_permit_alone(self):
        renewal = self.released_then_suspended()
        permit = self.permit()
        for action in ("mark_paid", "mark_unpaid"):
            with self.subTest(action=action):
                self.assertEqual(self.patch(renewal, {"action": action}).status_code, 200)
                self.assertEqual(self.permit(), permit)

    def test_an_older_released_renewal_never_overwrites_a_newer_permit(self):
        old = self.release(self.renewal(expiry=self.today - timedelta(days=5), number="SYN-OLD"))
        newer = self.release(self.renewal(expiry=self.today + timedelta(days=500), number="SYN-NEWER"))
        permit = self.permit()
        self.assertEqual(permit["permit_expiry_date"], add_one_year(newer.expiration_date))
        for payload in ({"action": "mark_released"}, {"action": "advance_stage"},
                        {"action": "resolve_overdue"}, {"submitted_requirements": []}):
            with self.subTest(payload=payload):
                self.assert_refused(old, payload)
        self.assertEqual(self.patch(old, {"remarks": HISTORY + " note"}).status_code, 200)
        self.assertEqual(self.permit(), permit)

    def test_an_open_renewal_is_edited_as_before(self):
        renewal = self.renewal(stage="requirements_review")
        for payload in ({"submitted_requirements": ["Water Test"]}, {"remarks": "Replaced"},
                        {"action": "advance_stage"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.patch(renewal, payload).status_code, 200)
        renewal.refresh_from_db()
        self.assertEqual((renewal.submitted_requirements, renewal.remarks, renewal.stage),
                         (["Water Test"], "Replaced", "inspection_scheduled"))


class HealthPermitTests(Fixture):
    """There are no Health Permit fields on the establishment: its renewals leave the sanitary permit alone."""

    def health(self, **extra):
        return self.renewal(permit_type="Health Permit", number="SYN-HEALTH", **extra)

    def test_releasing_a_health_permit_leaves_the_sanitary_permit(self):
        self.suspend()
        permit = self.permit()
        for payload in ({"action": "mark_released"}, {"action": "advance_stage"}, {"stage": "released"}):
            with self.subTest(payload=payload):
                renewal = self.release(self.health(), payload)
                self.assertEqual((renewal.stage, renewal.released_at), ("released", self.today))
                self.assertEqual(self.permit(), permit)

    def test_filing_a_released_health_permit_leaves_the_sanitary_permit(self):
        permit = self.permit()
        response = self.client.post(LIST, {
            "establishment": self.record.pk, "permit_number": "SYN-HEALTH", "permit_type": "Health Permit",
            "stage": "released", "expiration_date": self.today.isoformat()}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.permit(), permit)

    def test_extending_an_open_health_renewal_leaves_the_sanitary_permit(self):
        self.suspend()
        permit = self.permit()
        renewal = self.health(stage="lapsed", expiry=self.today - timedelta(days=9))
        self.assertEqual(self.patch(renewal, {"action": "resolve_overdue"}).status_code, 200)
        renewal.refresh_from_db()
        self.assertEqual(renewal.expiration_date, add_one_year(self.today))
        self.assertEqual(self.permit(), permit)

    def test_extending_an_open_sanitary_renewal_is_as_before(self):
        self.suspend()
        self.assertEqual(self.patch(self.renewal(stage="lapsed"), {"action": "resolve_overdue"}).status_code, 200)
        self.assertEqual((self.permit()["permit_expiry_date"], self.permit()["permit_status"]),
                         (add_one_year(self.today), "active"))
