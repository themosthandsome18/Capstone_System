"""S22: staff close an enforcement case once the owner complies ("Mark as complied")."""
import datetime
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import ActivityLog, Notification, ROLE_ADMIN, ROLE_SANITATION, SanitaryEstablishment, UserProfile
from .test_sanitation_enforcement_issuance import IssuanceFixture

OPEN_STAGES = ("warning", "nov_1", "nov_2", "nov_3")


@override_settings(USE_SEED_DATA=False)
class EnforcementCompliedTests(IssuanceFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.complied_url = self.url + "complied/"
        self.set_record(compliance_status="good_standing")

    def set_record(self, **values):
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(**values)

    def row(self):
        return SanitaryEstablishment.objects.values().get(pk=self.record.pk)

    def comply(self, previous="warning", note="Grease trap installed."):
        return self.client.post(self.complied_url, {
            "expected_previous_stage": previous, "note": note,
        }, format="json")

    def assert_refused(self, response, status, before):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(self.row(), before)
        self.assertEqual(self.events().count(), 0)
        self.assertFalse(Notification.objects.exists())

    def test_every_open_stage_returns_to_not_recorded_and_changes_nothing_else(self):
        for stage in OPEN_STAGES:
            with self.subTest(stage=stage):
                self.set_record(enforcement_stage=stage)
                before = self.row()
                response = self.comply(stage)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response.data["id"], self.record.pk)
                self.assertEqual(response.data["enforcement_stage"], "")
                self.assertTrue(response.data["changed"])
                after = self.row()
                self.assertEqual(after["enforcement_stage"], "")
                for key in before.keys() - {"enforcement_stage", "updated_at"}:
                    self.assertEqual(after[key], before[key], key)

    def test_permit_status_is_never_changed(self):
        for permit in ("active", "renewal_due", "conditional", "suspended", "no_permit"):
            with self.subTest(permit=permit):
                self.set_record(enforcement_stage="nov_2", permit_status=permit)
                self.assertEqual(self.comply("nov_2").status_code, 200)
                self.assertEqual(self.row()["permit_status"], permit)

    def test_activity_log_keeps_previous_stage_note_and_actor(self):
        self.set_record(enforcement_stage="nov_1")
        response = self.comply("nov_1", "  Naayos na ang kanal — “malinis” na.  ")
        self.assertEqual(response.status_code, 200, response.content)
        event = self.events().get()
        self.assertEqual((event.record_id, event.user_id, event.module, event.action),
                         (str(self.record.pk), self.user.pk, "sanitation", "update"))
        self.assertEqual(json.loads(event.record_label), {
            "previous_stage": "nov_1", "new_stage": "complied", "actor_id": self.user.pk,
            "note": "Naayos na ang kanal — “malinis” na.",
        })
        self.assertEqual(response.data["event_id"], event.pk)

    def test_longest_note_fits_the_log_column(self):
        limit = ActivityLog._meta.get_field("record_label").max_length
        self.set_record(enforcement_stage="warning")
        response = self.comply(note="ñ" * 150)
        self.assertEqual(response.status_code, 200, response.content)
        label = self.events().get().record_label
        self.assertLessEqual(len(label), limit)  # SQLite accepts any length; PostgreSQL does not
        self.assertEqual(json.loads(label)["note"], "ñ" * 150)

    def test_line_breaks_in_the_note_become_spaces(self):
        self.set_record(enforcement_stage="warning")
        self.assertEqual(self.comply(note="Fixed drain.\r\n\r\nNew bins.").status_code, 200)
        self.assertEqual(json.loads(self.events().get().record_label)["note"], "Fixed drain. New bins.")

    def test_note_too_long_for_the_log_is_refused_not_cut(self):
        self.set_record(enforcement_stage="warning")
        before = self.row()
        for note in ("x" * 151, '"' * 150):  # the second is within 150 but doubles when stored
            with self.subTest(note=note[:3]):
                response = self.comply(note=note)
                self.assert_refused(response, 400, before)
                self.assertIn("note", response.data)

    def test_blank_or_missing_note_is_refused(self):
        self.set_record(enforcement_stage="warning")
        before = self.row()
        for payload in ({"expected_previous_stage": "warning"},
                        {"expected_previous_stage": "warning", "note": ""},
                        {"expected_previous_stage": "warning", "note": "  \n\t "},
                        {"expected_previous_stage": "warning", "note": None}):
            with self.subTest(payload=payload):
                response = self.client.post(self.complied_url, payload, format="json")
                self.assert_refused(response, 400, before)
                self.assertIn("note", response.data)

    def test_expected_stage_is_required_and_extra_fields_are_refused(self):
        self.set_record(enforcement_stage="warning")
        before = self.row()
        for payload in ({"note": "Done"},
                        {"note": "Done", "expected_previous_stage": "unknown"},
                        {"note": "Done", "expected_previous_stage": "warning", "permit_status": "active"},
                        ["warning", "Done"]):
            with self.subTest(payload=payload):
                self.assert_refused(
                    self.client.post(self.complied_url, payload, format="json"), 400, before)

    def test_suspension_is_final(self):
        self.set_record(enforcement_stage="suspension", permit_status="suspended")
        before = self.row()
        response = self.comply("suspension")
        self.assert_refused(response, 400, before)
        self.assertEqual(response.data["detail"], "Suspension is final.")

    def test_not_recorded_is_refused(self):
        before = self.row()
        response = self.comply("")
        self.assert_refused(response, 400, before)
        self.assertEqual(response.data["code"], "no_enforcement_stage")

    def test_only_good_standing_may_comply(self):
        for status in ("for_completion", "violation", "upcoming", "no_permit", "not_yet_inspected"):
            with self.subTest(status=status):
                self.set_record(enforcement_stage="nov_1", compliance_status=status)
                before = self.row()
                response = self.comply("nov_1")
                self.assert_refused(response, 400, before)
                self.assertEqual(response.data["detail"], "Needs a passing re-inspection first.")

    def test_stale_expected_stage_conflicts(self):
        self.set_record(enforcement_stage="nov_2")
        before = self.row()
        for expected in ("", "warning", "nov_1", "nov_3"):
            with self.subTest(expected=expected):
                response = self.comply(expected)
                self.assert_refused(response, 409, before)
                self.assertEqual(response.data["code"], "stale_enforcement_stage")

    def test_a_repeated_submit_conflicts_and_logs_once(self):
        self.set_record(enforcement_stage="warning")
        self.assertEqual(self.comply().status_code, 200)
        self.assertEqual(self.comply().status_code, 409)
        self.assertEqual(self.events().count(), 1)

    def test_archived_establishment_conflicts(self):
        self.set_record(enforcement_stage="warning", is_archived=True, archived_at=timezone.now())
        before = self.row()
        response = self.comply()
        self.assert_refused(response, 409, before)
        self.assertEqual(response.data["code"], "establishment_archived")

    def test_admin_and_sanitation_only(self):
        for role in (ROLE_ADMIN, ROLE_SANITATION):
            with self.subTest(role=role):
                self.user.profile.role = role
                self.user.profile.save()
                self.set_record(enforcement_stage="warning")
                self.assertEqual(self.comply().status_code, 200)
        ActivityLog.objects.all().delete()
        Notification.objects.all().delete()
        self.set_record(enforcement_stage="warning")
        before = self.row()
        for role in ("tourism", "tourist", "establishment"):
            with self.subTest(role=role):
                self.user.profile.role = role
                self.user.profile.save()
                self.assert_refused(self.comply(), 403, before)
        self.client.force_authenticate(None)
        self.assertIn(self.comply().status_code, (401, 403))
        self.assertEqual(self.row(), before)

    def test_post_only_and_unknown_establishment(self):
        self.assertEqual(self.client.get(self.complied_url).status_code, 405)
        self.assertEqual(self.client.post(
            "/api/sanitation/establishments/999999/enforcement-stage/complied/",
            {"expected_previous_stage": "warning", "note": "Done"}, format="json",
        ).status_code, 404)

    def test_staff_are_notified_except_the_actor_and_without_the_note(self):
        admin = User.objects.create_user(username="complied_admin")
        UserProfile.objects.create(user=admin, role=ROLE_ADMIN)
        colleague = User.objects.create_user(username="complied_colleague")
        UserProfile.objects.create(user=colleague, role=ROLE_SANITATION, sanitation_account_type="office")
        # The actor is a recipient of these notices too, so leaving them out proves the exclusion.
        self.user.profile.sanitation_account_type = "office"
        self.user.profile.save()
        self.set_record(enforcement_stage="nov_3")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.comply("nov_3", "Private detail").status_code, 200)
        notices = Notification.objects.filter(related_model="SanitaryEnforcementStage")
        self.assertEqual(set(notices.values_list("recipient_user_id", flat=True)), {admin.pk, colleague.pk})
        notice = notices.first()
        self.assertEqual(notice.related_object_id, str(self.record.pk))
        self.assertIn("Synthetic issuance", notice.message)
        self.assertIn("Notice of Violation 3", notice.message)
        self.assertNotIn("Private detail", notice.title + notice.message)
        self.assertEqual(notice.action_url, f"/sanitation/establishments?establishment={self.record.pk}")

    def test_audit_failure_rolls_back_the_stage(self):
        self.set_record(enforcement_stage="warning")
        before = self.row()
        with patch("api.models.ActivityLog.objects.create", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaisesRegex(RuntimeError, "Synthetic audit failure"):
                self.comply()
        self.assertEqual(self.row(), before)

    def test_next_issue_after_complied_is_warning_again(self):
        self.set_record(enforcement_stage="nov_2", permit_expiry_date=datetime.date(2027, 1, 1))
        self.assertEqual(self.comply("nov_2").status_code, 200)
        self.assertEqual(self.issue("nov_3", "").status_code, 400)
        response = self.issue("warning", "")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["enforcement_stage"], "warning")

    def test_general_edit_still_cannot_clear_the_stage(self):
        self.set_record(enforcement_stage="warning")
        response = self.client.patch(
            f"/api/sanitation/establishments/{self.record.pk}/", {"enforcement_stage": ""}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.row()["enforcement_stage"], "warning")
