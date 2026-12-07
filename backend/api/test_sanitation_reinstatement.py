"""S23: the establishment edit lifts a Suspension, with a reason, after a passing re-inspection."""
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import ActivityLog, Notification, ROLE_ADMIN, ROLE_SANITATION, SanitaryEstablishment, UserProfile
from .test_sanitation_enforcement_issuance import IssuanceFixture

LIFTABLE = ("active", "renewal_due", "conditional")


@override_settings(USE_SEED_DATA=False)
class SuspensionReinstatementTests(IssuanceFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.detail = f"/api/sanitation/establishments/{self.record.pk}/"
        self.suspend()

    def set_record(self, **values):
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(**values)

    def suspend(self, **values):
        self.set_record(**{"enforcement_stage": "suspension", "permit_status": "suspended",
                           "compliance_status": "good_standing", **values})

    def row(self):
        return SanitaryEstablishment.objects.values().get(pk=self.record.pk)

    def patch(self, permit_status="active", reason="Passed re-inspection.", **extra):
        payload = {"permit_status": permit_status, **extra}
        if reason is not None:
            payload["reinstatement_reason"] = reason
        return self.client.patch(self.detail, payload, format="json")

    def assert_refused(self, response, status, before):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(self.row(), before)  # the whole save is rejected
        self.assertFalse(ActivityLog.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_each_allowed_status_lifts_the_suspension(self):
        for permit in LIFTABLE:
            with self.subTest(permit=permit):
                self.suspend()
                before = self.row()
                response = self.patch(permit, remarks=f"Lifted to {permit}")
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response.data["enforcement_stage"], "")
                self.assertEqual(response.data["permit_status"], permit)
                self.assertNotIn("reinstatement_reason", response.data)
                after = self.row()
                self.assertEqual(after["enforcement_stage"], "")
                self.assertEqual(after["permit_status"], permit)
                self.assertEqual(after["remarks"], f"Lifted to {permit}")
                for key in before.keys() - {"enforcement_stage", "permit_status", "remarks", "updated_at"}:
                    self.assertEqual(after[key], before[key], key)
                event = self.events().latest("pk")
                self.assertEqual((event.record_id, event.user_id, event.module, event.action),
                                 (str(self.record.pk), self.user.pk, "sanitation", "update"))
                self.assertEqual(json.loads(event.record_label), {
                    "from": "suspension", "action": "reinstated", "permit": permit,
                    "actor_id": self.user.pk, "reason": "Passed re-inspection.",
                })
        self.assertEqual(self.events().count(), 3)

    def test_put_lifts_it_too(self):
        response = self.client.put(self.detail, {
            "business_name": "Synthetic issuance", "owner_name": "Owner",
            "business_type": self.record.business_type_id, "barangay": "Daungan", "address": "Address",
            "permit_status": "conditional", "reinstatement_reason": "Cleared.",
        }, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual((self.row()["enforcement_stage"], self.row()["permit_status"]), ("", "conditional"))

    def test_missing_or_blank_reason_is_refused(self):
        before = self.row()
        for reason in (None, "", "   \n\t "):
            with self.subTest(reason=reason):
                response = self.patch(reason=reason, remarks="Must not be saved")
                self.assert_refused(response, 400, before)
                self.assertEqual(response.data["detail"], "Enter a reason for reinstatement.")

    def test_only_good_standing_may_be_reinstated(self):
        for status in ("for_completion", "violation", "upcoming", "no_permit", "not_yet_inspected"):
            with self.subTest(status=status):
                self.suspend(compliance_status=status)
                before = self.row()
                response = self.patch(remarks="Must not be saved")
                self.assert_refused(response, 400, before)
                self.assertEqual(response.data["detail"], "Needs a passing re-inspection first.")

    def test_a_claimed_compliance_status_does_not_count(self):
        self.suspend(compliance_status="violation")
        before = self.row()
        self.assert_refused(self.patch(compliance_status="good_standing"), 400, before)

    def test_other_target_statuses_stay_refused(self):
        before = self.row()
        response = self.patch("no_permit", has_permit=False)
        self.assert_refused(response, 400, before)
        self.assertEqual(
            response.data["detail"],
            "A suspension can only be lifted to Active, Active - Renewal Due or Conditional.",
        )
        self.assert_refused(self.patch("expired"), 400, before)

    def test_reason_length_and_log_column(self):
        before = self.row()
        for reason in ("x" * 151, '"' * 150):  # the second doubles when stored
            with self.subTest(reason=reason[:3]):
                self.assert_refused(self.patch("renewal_due", reason=reason), 400, before)
        response = self.patch("renewal_due", reason="ñ" * 150)
        self.assertEqual(response.status_code, 200, response.content)
        label = self.events().get().record_label
        # SQLite accepts any length; PostgreSQL does not.
        self.assertLessEqual(len(label), ActivityLog._meta.get_field("record_label").max_length)
        self.assertEqual(json.loads(label)["reason"], "ñ" * 150)

    def test_reason_is_trimmed_and_line_breaks_become_spaces(self):
        self.assertEqual(self.patch(reason="  Drain fixed.\r\n\r\nNew bins.  ").status_code, 200)
        self.assertEqual(json.loads(self.events().get().record_label)["reason"], "Drain fixed. New bins.")

    def test_a_reason_without_a_status_change_lifts_nothing(self):
        for payload in ({"remarks": "Edit", "reinstatement_reason": "Why"},
                        {"permit_status": "suspended", "reinstatement_reason": "Why"}):
            with self.subTest(payload=payload):
                response = self.client.patch(self.detail, payload, format="json")
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual((self.row()["enforcement_stage"], self.row()["permit_status"]),
                                 ("suspension", "suspended"))
        self.assertFalse(self.events().exists())

    def test_an_unsuspended_edit_is_unchanged_and_records_no_reinstatement(self):
        self.set_record(enforcement_stage="nov_1", permit_status="active")
        response = self.patch("conditional", reason="Ignored")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual((self.row()["enforcement_stage"], self.row()["permit_status"]), ("nov_1", "conditional"))
        self.assertFalse(self.events().exists())

    def test_the_stage_still_cannot_be_written_directly(self):
        before = self.row()
        response = self.patch(enforcement_stage="")
        self.assert_refused(response, 400, before)
        self.assertIn("enforcement_stage", response.data)

    def test_admin_and_sanitation_only(self):
        for role in (ROLE_ADMIN, ROLE_SANITATION):
            with self.subTest(role=role):
                self.user.profile.role = role
                self.user.profile.save()
                self.suspend()
                self.assertEqual(self.patch().status_code, 200)
        ActivityLog.objects.all().delete()
        Notification.objects.all().delete()
        self.suspend()
        before = self.row()
        for role in ("tourism", "tourist", "establishment"):
            with self.subTest(role=role):
                self.user.profile.role = role
                self.user.profile.save()
                self.assert_refused(self.patch(), 403, before)
        self.client.force_authenticate(None)
        self.assertIn(self.patch().status_code, (401, 403))
        self.assertEqual(self.row(), before)

    def test_archived_establishment_conflicts(self):
        self.set_record(is_archived=True, archived_at=timezone.now())
        before = self.row()
        response = self.patch()
        self.assert_refused(response, 409, before)
        self.assertEqual(response.data["code"], "establishment_archived")

    def test_staff_are_notified_except_the_actor_and_without_the_reason(self):
        admin = User.objects.create_user(username="reinstate_admin")
        UserProfile.objects.create(user=admin, role=ROLE_ADMIN)
        colleague = User.objects.create_user(username="reinstate_colleague")
        UserProfile.objects.create(user=colleague, role=ROLE_SANITATION, sanitation_account_type="office")
        # The actor is a recipient of these notices too, so leaving them out proves the exclusion.
        self.user.profile.sanitation_account_type = "office"
        self.user.profile.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.patch(reason="Private detail").status_code, 200)
        notices = Notification.objects.filter(related_model="SanitaryEnforcementStage")
        self.assertEqual(set(notices.values_list("recipient_user_id", flat=True)), {admin.pk, colleague.pk})
        notice = notices.first()
        self.assertEqual(notice.title, "Suspension lifted")
        self.assertIn("Synthetic issuance", notice.message)
        self.assertIn("Active", notice.message)
        self.assertNotIn("Private detail", notice.title + notice.message)
        self.assertEqual(notice.action_url, f"/sanitation/establishments?establishment={self.record.pk}")

    def test_audit_failure_rolls_back_the_whole_edit(self):
        before = self.row()
        with patch("api.models.ActivityLog.objects.create", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaisesRegex(RuntimeError, "Synthetic audit failure"):
                self.patch(remarks="Must not be saved")
        self.assertEqual(self.row(), before)

    def test_a_failed_save_after_lifting_rolls_everything_back(self):
        before = self.row()
        with patch("api.models.SanitaryEstablishment.save", side_effect=RuntimeError("Synthetic save failure")):
            with self.assertRaisesRegex(RuntimeError, "Synthetic save failure"):
                self.patch()
        self.assertEqual(self.row(), before)
        self.assertFalse(ActivityLog.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_a_plain_save_still_cannot_lift_a_suspension(self):
        stale = SanitaryEstablishment.objects.get(pk=self.record.pk)
        stale.permit_status = "active"
        stale.enforcement_stage = ""
        stale.save()
        self.assertEqual((self.row()["enforcement_stage"], self.row()["permit_status"]),
                         ("suspension", "suspended"))

    def test_next_issue_after_reinstatement_is_warning(self):
        self.assertEqual(self.patch().status_code, 200)
        self.assertEqual(self.issue("nov_1", "").status_code, 400)
        response = self.issue("warning", "")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["enforcement_stage"], "warning")
