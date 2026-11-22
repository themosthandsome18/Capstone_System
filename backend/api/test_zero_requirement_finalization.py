"""SAN-28 B4b: an inspection cannot be finalized while no requirements are configured."""
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection, SanitaryRequirement,
    UserProfile,
)

WEB = "/api/sanitation/inspections/"
MOBILE = "/api/mobile/sanitation/inspections/"
CODE = "no_requirements_configured"


@override_settings(USE_SEED_DATA=False)
class Fixture(TestCase):
    def setUp(self):
        self.empty = SanitaryBusinessType.objects.create(name="Synthetic unconfigured type")
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic configured type")
        self.requirement = SanitaryRequirement.objects.create(
            business_type=self.kind, permit_size="sp", requirement_name="Requirement A")
        self.unconfigured = self.establishment(self.empty)
        self.configured = self.establishment(self.kind)
        self.staff, self.client = self.account("sanitation")
        self.account("admin")  # A recipient, so a violation notification would be visible.

    def establishment(self, kind, size="sp"):
        return SanitaryEstablishment.objects.create(
            business_name=f"Synthetic {kind.name} {size}", owner_name="Synthetic Owner",
            business_type=kind, permit_size=size, barangay="Daungan", address="Synthetic",
            compliance_status="good_standing", permit_status="active")

    def account(self, role):
        user = User.objects.create_user(f"zero_{role}")
        UserProfile.objects.update_or_create(user=user, defaults={"role": role})
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        return user, client

    def body(self, establishment, items=None, **changes):
        body = {"establishment": establishment.pk, "inspection_date": "2026-03-10",
                "status_after_inspection": "violation", "is_draft": False, **changes}
        if items is not None:
            body["checklist_items"] = items
        return body

    @staticmethod
    def item(name="Requirement A", **changes):
        return {"requirement_name": name, "is_complied": True, **changes}

    def draft(self, establishment, *names):
        draft = SanitaryInspection.objects.create(
            establishment=establishment, inspector_name="Draft inspector",
            inspection_date="2026-03-10", is_draft=True)
        for name in names:
            draft.checklist_items.create(requirement_name=name, is_complied=True)
        return draft

    @staticmethod
    def detail(inspection):
        return f"{WEB}{inspection.pk}/"

    @staticmethod
    def database():
        return {model._meta.label: list(model._base_manager.order_by("pk").values())
                for model in apps.get_models()}

    def assert_blocked(self, request, type_name=None):
        before = self.database()
        with patch("api.services.notifications.notify_violation") as notify:
            response = request()
        self.assertEqual(response.status_code, 400)
        # Plain strings, not one-element lists: both clients display `detail` as it is.
        self.assertEqual(response.json(), {
            "code": CODE,
            "detail": (
                f"No sanitary requirements are configured for {type_name or self.empty.name}. "
                "Ask the Sanitation Section to add them before finalizing this inspection."
            ),
        })
        notify.assert_not_called()
        self.assertEqual(self.database(), before)


class FinalCreateBlockedTests(Fixture):
    def post(self, url, body):
        return lambda: self.client.post(url, body, format="json")

    def test_web_create_with_an_empty_checklist(self):
        self.assert_blocked(self.post(WEB, self.body(self.unconfigured, [])))

    def test_web_create_without_a_checklist(self):
        self.assert_blocked(self.post(WEB, self.body(self.unconfigured)))

    def test_web_create_without_the_draft_flag_is_final(self):
        body = self.body(self.unconfigured, [])
        body.pop("is_draft")
        self.assert_blocked(self.post(WEB, body))

    def test_mobile_create_as_the_apk_sends_it(self):
        self.assert_blocked(self.post(MOBILE, self.body(
            self.unconfigured, [], inspector_name="Inspector", findings="", remarks="",
            next_due_date="2026-04-10", status_after_inspection="good_standing")))

    def test_mobile_create_without_a_checklist(self):
        self.assert_blocked(self.post(MOBILE, self.body(self.unconfigured)))

    def test_mobile_multipart_create(self):
        self.assert_blocked(
            lambda: self.client.post(MOBILE, self.body(self.unconfigured), format="multipart"))

    def test_a_stale_checklist_gets_the_clear_code(self):
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                self.assert_blocked(self.post(url, self.body(self.unconfigured, [self.item("Removed")])))

    def test_every_status_is_blocked(self):
        for status in ("good_standing", "upcoming", "for_completion", "violation"):
            with self.subTest(status=status):
                self.assert_blocked(self.post(
                    WEB, self.body(self.unconfigured, [], status_after_inspection=status)))

    def test_a_list_for_the_other_size_only_does_not_count(self):
        kind = SanitaryBusinessType.objects.create(name="Synthetic large list only")
        SanitaryRequirement.objects.create(
            business_type=kind, permit_size="large", requirement_name="Large only")
        self.assert_blocked(self.post(WEB, self.body(self.establishment(kind), [])), kind.name)

    def test_a_blocked_photo_submission_stores_no_file(self):
        photo = SimpleUploadedFile("inspection.jpg", b"\xff\xd8\xff synthetic", "image/jpeg")
        with patch("api.views.mobile.save_image_file", return_value="synthetic.jpg") as save:
            self.assert_blocked(lambda: self.client.post(
                MOBILE, {**self.body(self.unconfigured), "photo": photo}, format="multipart"))
        save.assert_not_called()


class DraftFinalizationBlockedTests(Fixture):
    def finalize(self, draft, items=None, method="patch", establishment=None):
        body = self.body(establishment or draft.establishment, items)
        return lambda: getattr(self.client, method)(self.detail(draft), body, format="json")

    def test_put_and_patch_of_an_empty_draft(self):
        for method in ("put", "patch"):
            with self.subTest(method=method):
                self.assert_blocked(self.finalize(self.draft(self.unconfigured), [], method))

    def test_minimal_patch(self):
        draft = self.draft(self.unconfigured)
        self.assert_blocked(lambda: self.client.patch(self.detail(draft), {
            "is_draft": False, "status_after_inspection": "violation"}, format="json"))

    def test_retired_rows_without_resending_do_not_bypass(self):
        self.assert_blocked(self.finalize(self.draft(self.unconfigured, "Retired A", "Retired B")))

    def test_resent_retired_rows_do_not_bypass(self):
        draft = self.draft(self.unconfigured, "Retired A")
        row = draft.checklist_items.get()
        for method in ("put", "patch"):
            with self.subTest(method=method):
                self.assert_blocked(
                    self.finalize(draft, [self.item("Retired A", id=row.pk)], method))

    def test_a_catalogue_emptied_after_the_draft_was_saved(self):
        created = self.client.post(
            WEB, self.body(self.configured, [self.item()], is_draft=True), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.requirement.delete()
        self.assert_blocked(
            self.finalize(SanitaryInspection.objects.get(pk=created.data["id"])), self.kind.name)

    def test_moving_a_draft_to_an_unconfigured_establishment(self):
        self.assert_blocked(self.finalize(
            self.draft(self.configured), [], establishment=self.unconfigured))


class DraftsStillAllowedTests(Fixture):
    def test_draft_create_web_and_mobile(self):
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                response = self.client.post(
                    url, self.body(self.unconfigured, [], is_draft=True), format="json")
                self.assertEqual(response.status_code, 201, response.data)
                self.assertTrue(response.data["is_draft"])

    def test_draft_edit_put_and_patch(self):
        for method in ("put", "patch"):
            with self.subTest(method=method):
                draft = self.draft(self.unconfigured)
                response = getattr(self.client, method)(self.detail(draft), self.body(
                    self.unconfigured, [], is_draft=True, remarks="Edited"), format="json")
                self.assertEqual(response.status_code, 200, response.data)
                draft.refresh_from_db()
                self.assertEqual((draft.remarks, draft.is_draft, draft.finalized_at),
                                 ("Edited", True, None))

    def test_retired_rows_can_still_be_edited_in_a_draft(self):
        draft = self.draft(self.unconfigured, "Retired A")
        row = draft.checklist_items.get()
        response = self.client.patch(self.detail(draft), {"checklist_items": [
            self.item("Retired A", id=row.pk, is_complied=False)]}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        row.refresh_from_db()
        self.assertFalse(row.is_complied)

    def test_draft_delete(self):
        self.assertEqual(self.client.delete(self.detail(self.draft(self.unconfigured))).status_code, 204)

    def test_draft_photo_is_still_stored(self):
        photo = SimpleUploadedFile("inspection.jpg", b"\xff\xd8\xff synthetic", "image/jpeg")
        with patch("api.views.mobile.save_image_file", return_value="synthetic.jpg") as save:
            response = self.client.post(
                MOBILE, {**self.body(self.unconfigured, is_draft="true"), "photo": photo},
                format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        save.assert_called_once()


class ConfiguredUnaffectedTests(Fixture):
    def test_web_and_mobile_create(self):
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                response = self.client.post(url, self.body(self.configured, [self.item()]), format="json")
                self.assertEqual(response.status_code, 201, response.data)

    def test_mobile_multipart_with_a_checklist_and_photo(self):
        photo = SimpleUploadedFile("inspection.jpg", b"\xff\xd8\xff synthetic", "image/jpeg")
        with patch("api.views.mobile.save_image_file", return_value="synthetic.jpg") as save:
            response = self.client.post(MOBILE, {
                **self.body(self.configured), "photo": photo,
                "checklist_items[0]requirement_name": "Requirement A",
                "checklist_items[0]is_complied": "true",
            }, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        save.assert_called_once()
        self.assertEqual(
            [row["requirement_name"] for row in response.data["checklist_items"]], ["Requirement A"])

    def test_draft_finalization(self):
        draft = self.draft(self.configured, "Requirement A")
        response = self.client.patch(self.detail(draft), {
            "is_draft": False, "status_after_inspection": "violation"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def test_a_draft_moved_to_a_configured_establishment(self):
        draft = self.draft(self.unconfigured)
        response = self.client.patch(
            self.detail(draft), self.body(self.configured, [self.item()]), format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def test_optional_requirements_count_as_configured(self):
        SanitaryRequirement.objects.filter(pk=self.requirement.pk).update(is_required=False)
        response = self.client.post(WEB, self.body(self.configured, [self.item()]), format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_an_empty_checklist_keeps_its_own_message(self):
        response = self.client.post(WEB, self.body(self.configured, []), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Record at least one", str(response.json()["checklist_items"]))

    def test_a_missing_status_keeps_its_own_message(self):
        body = self.body(self.unconfigured, [])
        body.pop("status_after_inspection")
        response = self.client.post(WEB, body, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("status_after_inspection", response.json())

    def test_a_finalized_inspection_still_answers_409_first(self):
        final = SanitaryInspection.objects.create(
            establishment=self.unconfigured, inspector_name="Legacy", inspection_date="2026-03-01")
        response = self.client.patch(self.detail(final), {"is_draft": False}, format="json")
        self.assertEqual((response.status_code, response.json()["code"]), (409, "inspection_finalized"))

    def test_authorization_is_checked_first(self):
        _, tourism = self.account("tourism")
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                body = self.body(self.unconfigured, [])
                self.assertEqual(APIClient().post(url, body, format="json").status_code, 401)
                self.assertEqual(tourism.post(url, body, format="json").status_code, 403)
