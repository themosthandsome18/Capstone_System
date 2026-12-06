"""One optional photo on the WEB inspection create.

Multipart: the file in ``photo`` and the inspection, exactly as the JSON request, in ``payload``.
Without a photo the request is unchanged. A refused inspection stores nothing. Update and
finalize never take a file. Local file storage in a temporary folder; synthetic data only.
"""
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import (ActivityLog, Notification, SanitaryBusinessType, SanitaryEstablishment,
    SanitaryInspection, SanitaryRequirement, UserProfile)

WEB = "/api/sanitation/inspections/"
LONG_AGO = "2000-01-01T00:00:00+08:00"
JPEG = b"\xff\xd8\xff\xe0" + b"synthetic-jpeg" * 4
PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic-png" * 4


@override_settings(USE_SEED_DATA=False, PORTAL_REQUIREMENT_NOTES_FROM=LONG_AGO, MEDIA_URL="/media/")
class WebInspectionPhotoTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.media = Path(folder.name)
        storage = self.settings(MEDIA_ROOT=folder.name)
        storage.enable()
        self.addCleanup(storage.disable)
        self.today = timezone.localdate()
        kind = SanitaryBusinessType.objects.create(name="Synthetic photo type")
        for name in ("Requirement A", "Requirement B"):
            SanitaryRequirement.objects.create(business_type=kind, permit_size="sp", requirement_name=name)
        self.record = SanitaryEstablishment.objects.create(business_name="Synthetic photo shop",
            owner_name="Owner", business_type=kind, permit_size="sp", barangay="Daungan", address="Synthetic")
        self.client = self.account("synthetic_photo_staff", "sanitation", first_name="Paz", last_name="Reyes")
        # Someone to be told about a finalized inspection.
        self.account("synthetic_photo_admin", "admin")

    def account(self, username, role, **names):
        user = User.objects.create_user(username, **names)
        UserProfile.objects.update_or_create(user=user, defaults={"role": role})
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        return client

    def payload(self, draft=True, notes=("  Note A\nsecond  ", ""), **changes):
        current = SanitaryInspection.objects.filter(establishment=self.record, is_draft=False).order_by("-id").first()
        return {"establishment": self.record.pk, "inspection_date": self.today.isoformat(),
                "next_due_date": None, "findings": "  Findings  ", "remarks": "", "is_draft": draft,
                "base_inspection_id": current.pk if current else None,
                "checklist_items": [
                    {"requirement_name": "Requirement A", "is_complied": True, "notes": notes[0]},
                    {"requirement_name": "Requirement B", "is_complied": False, "notes": notes[1]}],
                **changes}

    @staticmethod
    def photo(content=JPEG, name="visit.jpg", content_type="image/jpeg"):
        return SimpleUploadedFile(name, content, content_type=content_type)

    def send(self, payload, photo=None, client=None):
        body = {"payload": json.dumps(payload), "photo": photo or self.photo()}
        return (client or self.client).post(WEB, body, format="multipart")

    def stored(self):
        return sorted(path for path in self.media.rglob("*") if path.is_file())

    def assert_nothing_saved(self, before=0):
        self.assertEqual(SanitaryInspection.objects.count(), before)
        self.assertEqual(self.stored(), [])

    # -- saving ------------------------------------------------------------------------------------

    def test_a_draft_created_with_a_photo_saves_the_file_and_its_address(self):
        response = self.send(self.payload())
        self.assertEqual(response.status_code, 201, response.content)
        inspection = SanitaryInspection.objects.get()
        [path] = self.stored()
        self.assertEqual(inspection.photo_documentation, f"/media/inspections/{path.name}")
        self.assertEqual(response.data["photo_documentation"], inspection.photo_documentation)
        self.assertEqual(path.read_bytes(), JPEG)

    def test_a_finalized_create_and_a_png_work_too(self):
        response = self.send(self.payload(draft=False), self.photo(PNG, "visit.png", "image/png"))
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(SanitaryInspection.objects.get().photo_documentation.endswith(".png"))

    def test_a_large_photo_is_saved(self):
        content = JPEG + b"x" * (3 * 1024 * 1024)  # Over the size Django keeps in memory.
        response = self.send(self.payload(), self.photo(content))
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.stored()[0].stat().st_size, len(content))

    def test_the_upload_replaces_any_address_the_client_sends(self):
        response = self.send(self.payload(photo_documentation="https://example.invalid/other.jpg"))
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.data["photo_documentation"].startswith("/media/inspections/"))

    def test_a_json_create_without_a_photo_is_unchanged(self):
        response = self.client.post(WEB, self.payload(), format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["photo_documentation"], "")
        self.assertEqual(self.stored(), [])

    def test_rows_notes_status_log_notices_and_inspector_match_with_and_without_a_photo(self):
        source = SanitaryInspection.objects.create(establishment=self.record, inspector_name="Earlier",
            inspection_date=self.today - timedelta(days=3), is_draft=False,
            finalized_at=timezone.now() - timedelta(days=3))
        for name in ("Requirement A", "Requirement B"):
            source.checklist_items.create(requirement_name=name, is_complied=False, notes=f"Carried {name}")
        for prefilled in (False, True):
            results = []
            for with_photo in (False, True):
                logs, notices = ActivityLog.objects.count(), Notification.objects.count()
                payload = self.payload(draft=False, notes=("Typed A", ""), inspector_name="Someone Else",
                                       **({"notes_prefilled": True} if prefilled else {}))
                response = (self.send(payload) if with_photo
                            else self.client.post(WEB, payload, format="json"))
                self.assertEqual(response.status_code, 201, response.content)
                inspection = SanitaryInspection.objects.get(pk=response.data["id"])
                results.append((
                    list(inspection.checklist_items.order_by("id").values_list("requirement_name", "is_complied", "notes")),
                    inspection.inspector_name, inspection.findings, inspection.status_after_inspection,
                    inspection.next_due_date, inspection.is_draft,
                    ActivityLog.objects.count() - logs, Notification.objects.count() - notices))
                inspection.delete()
            with self.subTest(prefilled=prefilled):
                self.assertEqual(results[0], results[1])
                self.assertEqual([row[2] for row in results[0][0]], ["Typed A", "" if prefilled else "Carried Requirement B"])
                self.assertEqual(results[0][1], "Paz Reyes")
                self.assertGreater(results[0][7], 0)

    # -- refusals ----------------------------------------------------------------------------------

    def test_a_wrong_type_is_refused_with_a_reason_and_nothing_is_saved(self):
        for photo in (self.photo(b"%PDF-1.7 synthetic", "scan.pdf", "application/pdf"),
                      self.photo(b"not really an image", "fake.jpg", "image/jpeg")):
            with self.subTest(photo=photo.name):
                response = self.send(self.payload(), photo)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertRegex(response.data["detail"], r"(Only JPG|not a valid image)")
                self.assert_nothing_saved()

    def test_a_photo_over_five_megabytes_is_refused(self):
        response = self.send(self.payload(), self.photo(JPEG + b"x" * (5 * 1024 * 1024)))
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.data["detail"], "File size exceeds 5MB limit.")
        self.assert_nothing_saved()

    def test_a_refused_inspection_leaves_no_file_behind(self):
        unknown = self.payload(checklist_items=[{"requirement_name": "Not a requirement", "is_complied": True}])
        response = self.send(unknown)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("checklist_items", response.data)
        self.assert_nothing_saved()
        response = self.send(self.payload(base_inspection_id=999999))
        self.assertIn(response.status_code, (400, 409), response.content)
        self.assert_nothing_saved()
        SanitaryEstablishment.objects.filter(pk=self.record.pk).update(is_archived=True)
        response = self.send(self.payload())
        self.assertEqual(response.status_code, 409, response.content)
        self.assert_nothing_saved()

    def test_a_photo_without_a_readable_payload_is_refused(self):
        for body in ({}, {"payload": "not json"}, {"payload": "[1]"}):
            with self.subTest(body=body):
                response = self.client.post(WEB, {**body, "photo": self.photo()}, format="multipart")
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn("payload", response.data["detail"])
                self.assert_nothing_saved()

    def test_a_storage_failure_saves_no_inspection(self):
        with patch("django.core.files.storage.FileSystemStorage.save", side_effect=OSError("synthetic")):
            response = self.send(self.payload())
        self.assertEqual(response.status_code, 503, response.content)
        self.assertNotIn("synthetic", response.content.decode())
        self.assert_nothing_saved()

    def test_other_roles_store_nothing(self):
        response = self.send(self.payload(), client=self.account("synthetic_tourism", "tourism"))
        self.assertEqual(response.status_code, 403, response.content)
        self.assert_nothing_saved()

    # -- update and finalize -----------------------------------------------------------------------

    def test_update_and_finalize_never_take_a_file(self):
        created = self.client.post(WEB, self.payload(), format="json").data
        url = f"{WEB}{created['id']}/"
        response = self.client.patch(url, {"findings": "Edited", "photo": self.photo()}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        response = self.client.patch(url, {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["photo_documentation"], "")
        self.assertEqual(self.stored(), [])

    def test_a_drafts_photo_survives_its_finalization(self):
        created = self.send(self.payload()).data
        response = self.client.patch(f"{WEB}{created['id']}/", {"is_draft": False}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["photo_documentation"], created["photo_documentation"])
        self.assertEqual(len(self.stored()), 1)
