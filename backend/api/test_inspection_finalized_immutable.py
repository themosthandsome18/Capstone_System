"""SAN-28 B1: finalized inspections are immutable through the API and Django admin.

The admin tests need django.contrib.admin, its middleware and admin URLs; they skip without them.
"""
from unittest import skipUnless
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import Permission, User
from django.db.models.query import QuerySet
from django.test import Client, TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (
    ActivityLog, Notification, SanitaryBusinessType, SanitaryEstablishment,
    SanitaryInspection, SanitaryInspectionChecklistItem, SanitaryRequirement, UserProfile,
)


class FinalizedInspectionFixture:
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic immutable type")
        self.other_kind = SanitaryBusinessType.objects.create(name="Synthetic other type")
        for kind, name in ((self.kind, "Requirement A"), (self.kind, "Requirement B"),
                           (self.other_kind, "Other requirement")):
            SanitaryRequirement.objects.create(
                business_type=kind, permit_size="sp", requirement_name=name)
        # The establishment deliberately differs from the old result, so any re-sync is visible.
        self.record = self.establishment(self.kind, compliance_status="good_standing",
                                         permit_status="active")
        self.other = self.establishment(self.other_kind)
        self.final = SanitaryInspection.objects.create(
            establishment=self.record, inspector_name="Stored inspector",
            inspection_date="2026-01-10", next_due_date="2026-07-10", findings="Stored findings",
            remarks="Stored remarks", status_after_inspection="violation", is_draft=False)
        self.final_row = self.final.checklist_items.create(
            requirement_name="Requirement A", is_complied=True, notes="Stored note")
        self.final.checklist_items.create(requirement_name="Requirement B", notes="Second note")
        self.draft = SanitaryInspection.objects.create(
            establishment=self.record, inspector_name="Draft inspector",
            inspection_date="2026-02-10", status_after_inspection="for_completion", is_draft=True)
        self.draft_row = self.draft.checklist_items.create(
            requirement_name="Requirement A", notes="Draft note")

    def establishment(self, kind, **values):
        return SanitaryEstablishment.objects.create(
            business_name="Synthetic " + kind.name, owner_name="Synthetic Owner",
            business_type=kind, permit_size="sp", barangay="Daungan", address="Synthetic", **values)

    @staticmethod
    def snapshot():
        return {model.__name__: list(model.objects.order_by("pk").values()) for model in (
            SanitaryInspection, SanitaryInspectionChecklistItem, SanitaryEstablishment,
            Notification, ActivityLog)}


@override_settings(USE_SEED_DATA=False)
class FinalizedInspectionAPITests(FinalizedInspectionFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.client = self.client_for("sanitation")
        self.final_url = self.url(self.final.pk)
        self.draft_url = self.url(self.draft.pk)

    @staticmethod
    def url(pk):
        return f"/api/sanitation/inspections/{pk}/"

    def client_for(self, role):
        user = User.objects.create_user(username="immutable_" + role)
        UserProfile.objects.update_or_create(user=user, defaults={"role": role})
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        return client

    def payload(self, **changes):
        return {
            "establishment": self.record.pk, "inspection_date": "2026-01-10",
            "status_after_inspection": "violation", "is_draft": False,
            "findings": "Changed findings",
            "checklist_items": [{"requirement_name": "Requirement B", "is_complied": True}],
            **changes,
        }

    def assert_blocked(self, method, url, body=None, client=None):
        before = self.snapshot()
        response = getattr(client or self.client, method)(url, body, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "inspection_finalized")
        self.assertIn("cannot be edited or deleted", response.data["detail"])
        self.assertEqual(self.snapshot(), before)

    def test_put_is_blocked_and_changes_nothing(self):
        self.assert_blocked("put", self.final_url, self.payload())

    def test_put_cannot_flip_back_to_draft(self):
        self.assert_blocked("put", self.final_url, self.payload(is_draft=True))

    def test_patch_metadata_is_blocked(self):
        self.assert_blocked("patch", self.final_url, {"remarks": "Changed"})

    def test_patch_cannot_flip_back_to_draft(self):
        self.assert_blocked("patch", self.final_url, {"is_draft": True})

    def test_patch_cannot_change_status(self):
        self.assert_blocked("patch", self.final_url, {"status_after_inspection": "good_standing"})

    def test_patch_cannot_replace_rows(self):
        self.assert_blocked("patch", self.final_url, {
            "checklist_items": [{"requirement_name": "Requirement A", "is_complied": False}]})

    def test_patch_cannot_reassign(self):
        self.assert_blocked("patch", self.final_url, {"establishment": self.other.pk})

    def test_empty_patch_cannot_resync_an_old_result(self):
        self.assert_blocked("patch", self.final_url, {})

    def test_invalid_body_gets_409_before_validation(self):
        self.assert_blocked("patch", self.final_url, {"inspection_date": "not a date"})

    def test_delete_is_blocked_and_keeps_rows(self):
        self.assert_blocked("delete", self.final_url)

    def test_admin_role_is_blocked_too(self):
        client = self.client_for("admin")
        self.assert_blocked("patch", self.final_url, {"remarks": "Changed"}, client=client)
        self.assert_blocked("delete", self.final_url, client=client)

    def test_mobile_created_final_inspection_is_blocked(self):
        created = self.client.post(
            "/api/mobile/sanitation/inspections/", self.payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        pk = SanitaryInspection.objects.latest("pk").pk
        self.assert_blocked("patch", self.url(pk), {"remarks": "Changed"})
        self.assert_blocked("delete", self.url(pk))

    def test_web_created_final_inspection_is_blocked(self):
        created = self.client.post("/api/sanitation/inspections/", self.payload(), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assert_blocked("put", self.url(created.data["id"]), self.payload())

    def test_draft_becomes_immutable_once_finalized(self):
        done = self.client.patch(
            self.draft_url, {"is_draft": False, "status_after_inspection": "violation"},
            format="json")
        self.assertEqual(done.status_code, 200, done.data)
        self.assert_blocked("patch", self.draft_url, {"remarks": "Too late"})

    def test_delete_locks_the_inspection_before_deciding(self):
        original = QuerySet.select_for_update
        with patch.object(QuerySet, "select_for_update", autospec=True, side_effect=original) as lock:
            response = self.client.delete(self.draft_url)
        self.assertEqual(response.status_code, 204)
        self.assertIn(SanitaryInspection, [call.args[0].model for call in lock.call_args_list])

    def test_final_inspection_can_still_be_read(self):
        response = self.client.get(self.final_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["checklist_items"]), 2)

    def test_missing_inspection_is_still_404(self):
        for method in ("put", "patch", "delete"):
            response = getattr(self.client, method)(self.url(999999), {}, format="json")
            self.assertEqual(response.status_code, 404)

    def test_authorization_is_checked_before_the_finalized_rule(self):
        before = self.snapshot()
        self.assertEqual(APIClient().delete(self.final_url).status_code, 401)
        self.assertEqual(self.client_for("tourism").delete(self.final_url).status_code, 403)
        self.assertEqual(self.snapshot(), before)

    def test_draft_can_still_be_edited_without_touching_the_establishment(self):
        before = self.snapshot()
        response = self.client.patch(self.draft_url, {"remarks": "Draft edit"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.remarks, "Draft edit")
        after = self.snapshot()
        for name in ("SanitaryEstablishment", "SanitaryInspectionChecklistItem"):
            self.assertEqual(after[name], before[name])

    def test_draft_can_still_be_replaced_with_put(self):
        response = self.client.put(self.draft_url, self.payload(is_draft=True, checklist_items=[
            {"id": self.draft_row.pk, "requirement_name": "Requirement A", "is_complied": True},
        ]), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.draft_row.refresh_from_db()
        self.assertTrue(self.draft_row.is_complied)

    def test_draft_edits_are_still_validated(self):
        kept = {"id": self.draft_row.pk, "requirement_name": "Requirement A", "is_complied": False}
        for body in (
            {"checklist_items": [kept, {"requirement_name": "Invented", "is_complied": False}]},
            {"establishment": self.other.pk},
        ):
            before = self.snapshot()
            response = self.client.patch(self.draft_url, body, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertEqual(self.snapshot(), before)

    def test_draft_can_still_be_deleted(self):
        self.assertEqual(self.client.delete(self.draft_url).status_code, 204)
        self.assertFalse(SanitaryInspection.objects.filter(pk=self.draft.pk).exists())
        self.assertFalse(
            SanitaryInspectionChecklistItem.objects.filter(pk=self.draft_row.pk).exists())

    def test_finalizing_a_draft_still_applies_its_result(self):
        response = self.client.patch(
            self.draft_url, {"is_draft": False, "status_after_inspection": "violation"},
            format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.draft.refresh_from_db()
        self.record.refresh_from_db()
        self.assertFalse(self.draft.is_draft)
        self.assertEqual(self.record.compliance_status, "violation")
        self.assertEqual(list(self.draft.checklist_items.values_list("pk", "notes")),
                         [(self.draft_row.pk, "Draft note")])


@skipUnless(apps.is_installed("django.contrib.admin"), "Requires django.contrib.admin")
@override_settings(USE_SEED_DATA=False, STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class FinalizedInspectionAdminTests(FinalizedInspectionFixture, TestCase):
    inspections = "/admin/api/sanitaryinspection/"
    items = "/admin/api/sanitaryinspectionchecklistitem/"

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_superuser("immutable_super", password=None)
        self.client = Client()
        self.client.force_login(self.user)

    def form(self, inspection, rows=None, **changes):
        existing = list(inspection.checklist_items.order_by("pk")) if inspection else []
        rows = existing if rows is None else rows
        data = {
            "establishment": self.record.pk, "inspector_name": "Admin inspector",
            "inspection_date": "2026-03-10", "next_due_date": "",
            "findings": "Admin findings", "remarks": "", "photo_documentation": "",
            "status_after_inspection": "for_completion",
            "checklist_items-TOTAL_FORMS": len(rows),
            "checklist_items-INITIAL_FORMS": sum(1 for row in rows if row.pk),
            "checklist_items-MIN_NUM_FORMS": 0, "checklist_items-MAX_NUM_FORMS": 1000,
            "_save": "Save",
        }
        for index, row in enumerate(rows):
            prefix = f"checklist_items-{index}-"
            data.update({
                prefix + "id": row.pk or "", prefix + "inspection": inspection.pk if inspection else "",
                prefix + "requirement_name": row.requirement_name, prefix + "notes": row.notes,
            })
        return {**data, **changes}

    def item_form(self, inspection, **changes):
        return {"inspection": inspection.pk, "requirement_name": "Admin row", "notes": "Admin note",
                "_save": "Save", **changes}

    def assert_denied(self, url, body=None):
        before = self.snapshot()
        response = self.client.get(url) if body is None else self.client.post(url, body)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.snapshot(), before)

    def test_final_inspection_page_is_view_only(self):
        response = self.client.get(f"{self.inspections}{self.final.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["has_change_permission"])
        self.assertFalse(response.context["has_delete_permission"])
        inline = response.context["inline_admin_formsets"][0]
        self.assertFalse(inline.has_add_permission)
        self.assertFalse(inline.has_change_permission)
        self.assertFalse(inline.has_delete_permission)
        self.assertNotContains(response, 'name="_save"')
        self.assertNotContains(response, 'name="findings"')
        self.assertContains(response, "Stored findings")
        self.assertContains(response, "Stored note")

    def test_final_inspection_cannot_be_changed(self):
        self.assert_denied(f"{self.inspections}{self.final.pk}/change/", self.form(self.final))

    def test_final_inspection_cannot_be_flipped_back_to_draft(self):
        self.assert_denied(f"{self.inspections}{self.final.pk}/change/",
                           self.form(self.final, is_draft="on"))

    def test_final_rows_cannot_be_removed_through_the_inline(self):
        self.assert_denied(f"{self.inspections}{self.final.pk}/change/",
                           self.form(self.final, **{"checklist_items-0-DELETE": "on"}))

    def test_final_inspection_cannot_be_deleted(self):
        url = f"{self.inspections}{self.final.pk}/delete/"
        self.assert_denied(url)
        self.assert_denied(url, {"post": "yes"})

    def test_bulk_delete_with_a_final_inspection_deletes_nothing(self):
        self.assert_denied(self.inspections, {
            "action": "delete_selected", "post": "yes",
            "_selected_action": [self.final.pk, self.draft.pk]})

    def test_stale_form_cannot_undo_a_finalization(self):
        url = f"{self.inspections}{self.draft.pk}/change/"
        self.assertEqual(self.client.get(url).status_code, 200)
        body = self.form(self.draft, is_draft="on")
        SanitaryInspection.objects.filter(pk=self.draft.pk).update(is_draft=False)
        self.assert_denied(url, body)

    def test_admin_form_post_locks_the_inspection(self):
        original = QuerySet.select_for_update
        with patch.object(QuerySet, "select_for_update", autospec=True, side_effect=original) as lock:
            response = self.client.post(f"{self.inspections}{self.draft.pk}/change/",
                                        self.form(self.draft, is_draft="on"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(SanitaryInspection, [call.args[0].model for call in lock.call_args_list])

    def test_staff_with_every_permission_is_denied_too(self):
        staff = User.objects.create_user("immutable_staff", is_staff=True)
        staff.user_permissions.set(Permission.objects.filter(content_type__app_label="api"))
        self.client.force_login(staff)
        self.assertEqual(
            self.client.get(f"{self.inspections}{self.final.pk}/change/").status_code, 200)
        self.assert_denied(f"{self.inspections}{self.final.pk}/change/", self.form(self.final))
        self.assert_denied(f"{self.inspections}{self.final.pk}/delete/", {"post": "yes"})

    def test_final_row_page_is_view_only(self):
        response = self.client.get(f"{self.items}{self.final_row.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["has_change_permission"])
        self.assertFalse(response.context["has_delete_permission"])
        self.assertNotContains(response, 'name="requirement_name"')

    def test_final_row_cannot_be_changed_or_moved_out(self):
        url = f"{self.items}{self.final_row.pk}/change/"
        self.assert_denied(url, self.item_form(self.final))
        self.assert_denied(url, self.item_form(self.draft))

    def test_final_row_cannot_be_deleted(self):
        self.assert_denied(f"{self.items}{self.final_row.pk}/delete/", {"post": "yes"})

    def test_bulk_delete_with_a_final_row_deletes_nothing(self):
        self.assert_denied(self.items, {
            "action": "delete_selected", "post": "yes",
            "_selected_action": [self.final_row.pk, self.draft_row.pk]})

    def test_row_cannot_be_added_to_a_final_inspection(self):
        before = self.snapshot()
        response = self.client.post(self.items + "add/", self.item_form(self.final))
        self.assertEqual(response.status_code, 200)
        self.assertIn("inspection", response.context["adminform"].form.errors)
        self.assertEqual(self.snapshot(), before)

    def test_draft_row_cannot_be_moved_into_a_final_inspection(self):
        before = self.snapshot()
        response = self.client.post(f"{self.items}{self.draft_row.pk}/change/",
                                    self.item_form(self.final))
        self.assertEqual(response.status_code, 200)
        self.assertIn("inspection", response.context["adminform"].form.errors)
        self.assertEqual(self.snapshot(), before)

    def test_draft_and_its_rows_remain_editable(self):
        url = f"{self.inspections}{self.draft.pk}/change/"
        self.assertTrue(self.client.get(url).context["has_change_permission"])
        response = self.client.post(url, self.form(self.draft, **{
            "is_draft": "on", "checklist_items-0-notes": "Admin edit"}))
        self.assertEqual(response.status_code, 302)
        self.draft_row.refresh_from_db()
        self.assertEqual(self.draft_row.notes, "Admin edit")

    def test_draft_row_can_still_be_added_edited_and_deleted(self):
        self.assertEqual(
            self.client.post(self.items + "add/", self.item_form(self.draft)).status_code, 302)
        row = self.draft.checklist_items.get(requirement_name="Admin row")
        self.assertEqual(self.client.post(f"{self.items}{row.pk}/change/", self.item_form(
            self.draft, notes="Edited")).status_code, 302)
        self.assertEqual(
            self.client.post(f"{self.items}{row.pk}/delete/", {"post": "yes"}).status_code, 302)
        self.assertFalse(self.draft.checklist_items.filter(pk=row.pk).exists())

    def test_draft_can_still_be_deleted(self):
        response = self.client.post(f"{self.inspections}{self.draft.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SanitaryInspection.objects.filter(pk=self.draft.pk).exists())

    def test_drafts_can_still_be_bulk_deleted(self):
        response = self.client.post(self.inspections, {
            "action": "delete_selected", "post": "yes", "_selected_action": [self.draft.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SanitaryInspection.objects.filter(pk=self.draft.pk).exists())

    def stored_draft_form(self, **changes):
        return self.form(self.draft, **{
            "inspector_name": "Draft inspector", "inspection_date": "2026-02-10",
            "findings": "", **changes})

    def test_draft_page_has_no_finalize_control(self):
        response = self.client.get(f"{self.inspections}{self.draft.pk}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["has_change_permission"])
        self.assertContains(response, 'name="_save"')
        self.assertNotContains(response, 'name="is_draft"')

    def test_admin_cannot_finalize_a_draft(self):
        def stored():
            state = self.snapshot()
            for row in state["SanitaryInspection"]:
                row.pop("updated_at")  # An admin save always refreshes this timestamp.
            return state

        for flag in (None, "", "False", "false", "0"):
            with self.subTest(is_draft=flag):
                SanitaryInspection.objects.filter(pk=self.draft.pk).update(is_draft=True)
                body = self.stored_draft_form()
                if flag is not None:
                    body["is_draft"] = flag
                before = stored()
                response = self.client.post(f"{self.inspections}{self.draft.pk}/change/", body)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(stored(), before)

    def test_draft_edit_without_the_flag_saves_and_stays_a_draft(self):
        added = SanitaryInspectionChecklistItem(requirement_name="Requirement B", notes="Added")
        response = self.client.post(f"{self.inspections}{self.draft.pk}/change/",
                                    self.form(self.draft, [self.draft_row, added]))
        self.assertEqual(response.status_code, 302)
        self.draft.refresh_from_db()
        self.assertTrue(self.draft.is_draft)
        self.assertEqual(self.draft.findings, "Admin findings")
        self.assertEqual(sorted(self.draft.checklist_items.values_list("notes", flat=True)),
                         ["Added", "Draft note"])

    def test_invalid_finalization_redisplays_an_editable_form(self):
        # On redisplay Django passes the posted object; the rule must use the stored one.
        response = self.client.post(f"{self.inspections}{self.draft.pk}/change/",
                                    self.form(self.draft, inspection_date="not a date"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["has_change_permission"])
        self.assertTrue(response.context["inline_admin_formsets"][0].has_change_permission)

    def test_admin_add_page_is_refused(self):
        self.assert_denied(self.inspections + "add/")

    def test_admin_add_post_is_refused(self):
        added = SanitaryInspectionChecklistItem(requirement_name="Requirement B", notes="New row")
        self.assert_denied(self.inspections + "add/", self.form(None, [added]))

    def test_admin_add_of_a_draft_is_refused_too(self):
        self.assert_denied(self.inspections + "add/", self.form(None, [], is_draft="on"))

    def test_staff_with_every_permission_cannot_add(self):
        staff = User.objects.create_user("immutable_adder", is_staff=True)
        staff.user_permissions.set(Permission.objects.filter(content_type__app_label="api"))
        self.client.force_login(staff)
        self.assert_denied(self.inspections + "add/")
        self.assert_denied(self.inspections + "add/", self.form(None, []))

    def test_save_as_new_cannot_create_an_inspection(self):
        for inspection in (self.draft, self.final):
            with self.subTest(is_draft=inspection.is_draft):
                self.assert_denied(f"{self.inspections}{inspection.pk}/change/",
                                   self.form(inspection, _saveasnew="1"))

    def test_admin_offers_no_add_inspection_link(self):
        for url in ("/admin/", self.inspections, self.items + "add/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, self.inspections + "add/")
