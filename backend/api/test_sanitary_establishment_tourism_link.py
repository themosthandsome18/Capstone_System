"""Phase 2: storage for an explicit Sanitation establishment <-> Tourism resort link.

Model fields and migration only. No endpoint writes or reads the link yet, and
no existing payload may expose it.

Run isolated, from backend:
    venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitary_establishment_tourism_link
"""
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import LiveServerTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import Resort, SanitaryBusinessType, SanitaryEstablishment, UserProfile
from api.seeders import sync_seed_resorts
from api.serializers import SanitaryEstablishmentSerializer
from api.services.sanitation import with_establishment_rollups
from api.views.mobile import serialize_mobile_sanitation_establishment

# Frozen from the code at a111475 (before Phase 2): the link must not leak.
WEB_KEYS = {
    "account_username", "address", "barangay", "business_name", "business_type", "business_type_name",
    "compliance_status", "compliance_status_label", "contact_number", "coordinates", "created_at",
    "enforcement_stage", "enforcement_stage_label", "has_permit", "id", "inspection_frequency",
    "is_account_linked", "latitude", "location_accuracy_m", "location_captured_at", "location_reported_mock",
    "location_source", "longitude", "open_complaints", "owner_name", "permit_expiry_date", "permit_issued_date",
    "permit_number", "permit_size", "permit_size_label", "permit_status", "permit_status_label", "remarks",
    "risk_level", "risk_score", "sitio", "sitio_reference", "sitio_source", "tracking_code_issued_at",
    "tracking_code_issued_by_name", "updated_at",
    # 0087 archive fields (owner-approved addition).
    "is_archived", "archived_at", "archived_by_name", "archive_reason",
}
MOBILE_KEYS = {
    "address", "barangay", "business_name", "business_type", "business_type_name", "compliance_status",
    "compliance_status_label", "contact_number", "has_permit", "id", "inspection_frequency", "latitude",
    "location_accuracy_m", "location_captured_at", "location_reported_mock", "location_source", "longitude",
    "open_complaints", "owner_name", "permit_expiry_date", "permit_issued_date", "permit_number", "permit_size",
    "permit_status", "permit_status_label", "sitio", "sitio_reference", "sitio_source",
}
# Phase 3 deliberately added the minimal linked-establishment summary to this endpoint.
TOURISM_RESORT_KEYS = {"resort_id", "resort_name", "type", "location", "is_active", "sanitation_establishment"}
LINK_SUMMARY_KEYS = {"id", "business_name", "compliance_status", "permit_status", "linked_at",
                     "is_archived"}  # 0087: additive archive flag (owner-approved addition)
LINK_FIELDS = ("tourism_resort", "tourism_linked_by", "tourism_linked_at")


def make_resort(resort_id, name="Synthetic Resort", **extra):
    data = dict(resort_id=resort_id, resort_name=name, type="Beach Resort", location="Synthetic",
                short_description="Synthetic", access="Land", latitude=14.19, longitude=121.73)
    data.update(extra)
    return Resort.objects.create(**data)


class LinkFixture:
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(name="Resort / Picnic Ground")
        self.staff = User.objects.create_user("synthetic_link_staff")
        UserProfile.objects.create(user=self.staff, role="sanitation")
        self.first = self.establishment("Synthetic Linked Resort")
        self.second = self.establishment("Synthetic Other Resort")
        self.resort = make_resort(801, "Synthetic Linked Resort")
        self.other_resort = make_resort(802, "Synthetic Unlinked Resort")

    def establishment(self, name):
        return SanitaryEstablishment.objects.create(
            business_name=name, owner_name="Synthetic owner", business_type=self.kind,
            permit_size="large", barangay="Abo-abo", address="Synthetic address")

    def link(self, establishment, resort):
        establishment.tourism_resort = resort
        establishment.tourism_linked_by = self.staff
        establishment.tourism_linked_at = timezone.now()
        establishment.save()


@override_settings(USE_SEED_DATA=False)
class TourismLinkStorageTests(LinkFixture, TestCase):
    def test_existing_and_new_establishments_default_to_unlinked(self):
        for row in SanitaryEstablishment.objects.values(*LINK_FIELDS):
            self.assertEqual(row, {"tourism_resort": None, "tourism_linked_by": None, "tourism_linked_at": None})

    def test_one_resort_cannot_be_linked_to_two_establishments(self):
        self.link(self.first, self.resort)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.link(self.second, self.resort)
        self.second.refresh_from_db()
        self.assertIsNone(self.second.tourism_resort_id)

    def test_one_establishment_holds_one_resort(self):
        self.link(self.first, self.resort)
        self.link(self.first, self.other_resort)  # replaces; a one-to-one holds one value
        self.first.refresh_from_db()
        self.assertEqual(self.first.tourism_resort_id, self.other_resort.pk)
        self.assertEqual(SanitaryEstablishment.objects.filter(tourism_resort__isnull=False).count(), 1)

    def test_linked_resort_delete_is_protected_and_unlinked_delete_is_not(self):
        self.link(self.first, self.resort)
        with self.assertRaises(ProtectedError), transaction.atomic():
            self.resort.delete()
        self.assertTrue(Resort.objects.filter(pk=self.resort.pk).exists())
        self.other_resort.delete()
        self.assertFalse(Resort.objects.filter(pk=self.other_resort.pk).exists())
        self.assertEqual(SanitaryEstablishment.objects.count(), 2)

    def test_reverse_accessor(self):
        self.link(self.first, self.resort)
        self.assertEqual(Resort.objects.get(pk=self.resort.pk).sanitation_establishment, self.first)
        unlinked = Resort.objects.get(pk=self.other_resort.pk)
        self.assertFalse(hasattr(unlinked, "sanitation_establishment"))
        self.assertIsNone(SanitaryEstablishment.objects.filter(tourism_resort=unlinked).first())
        self.assertEqual(list(Resort.objects.filter(sanitation_establishment__isnull=True)
                              .values_list("pk", flat=True)), [802])

    def test_provenance_without_a_resort_is_rejected_by_the_database(self):
        for fields in ({"tourism_linked_by": self.staff}, {"tourism_linked_at": timezone.now()}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                SanitaryEstablishment.objects.filter(pk=self.first.pk).update(**fields)
        # A link whose staff account was later deleted (SET_NULL) stays valid.
        self.link(self.first, self.resort)
        self.staff.delete()
        self.first.refresh_from_db()
        self.assertEqual((self.first.tourism_resort_id, self.first.tourism_linked_by_id), (self.resort.pk, None))

    def test_existing_payloads_do_not_expose_the_link(self):
        self.link(self.first, self.resort)
        row = with_establishment_rollups(
            SanitaryEstablishment.objects.select_related("business_type").filter(pk=self.first.pk)).get()
        self.assertEqual(set(SanitaryEstablishmentSerializer(row).data), WEB_KEYS)
        self.assertEqual(set(serialize_mobile_sanitation_establishment(row)), MOBILE_KEYS)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=self.staff).key)
        rows = client.get("/api/sanitation/tourism-resorts/").data
        self.assertTrue(rows and all(set(item) == TOURISM_RESORT_KEYS for item in rows))
        linked = next(item for item in rows if item["resort_id"] == self.resort.pk)["sanitation_establishment"]
        self.assertEqual(set(linked), LINK_SUMMARY_KEYS)  # never linked_by/user

    def test_seeder_keeps_linked_non_seed_resorts(self):
        self.link(self.first, self.resort)
        seed = {"resort_id": 803, "resort_name": "Synthetic Seed", "type": "Beach Resort",
                "location": "Synthetic", "short_description": "Synthetic", "access": "Land",
                "latitude": 14.19, "longitude": 121.73}
        sync_seed_resorts([seed])  # must not raise ProtectedError
        self.assertEqual(sorted(Resort.objects.values_list("pk", flat=True)), [801, 803])
        self.first.refresh_from_db()
        self.assertEqual(self.first.tourism_resort_id, 801)


@override_settings(USE_SEED_DATA=False)
class TourismLinkHTTPTests(LinkFixture, LiveServerTestCase):
    host = "127.0.0.1"

    def get(self, path):
        token, _ = Token.objects.get_or_create(user=self.staff)
        request = Request(self.live_server_url + path, headers={"Authorization": "Token " + token.key})
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def test_real_http_establishment_list_and_detail_shapes_unchanged_when_linked(self):
        self.link(self.first, self.resort)
        status, rows = self.get("/api/sanitation/establishments/")
        self.assertEqual(status, 200)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(set(row) == WEB_KEYS for row in rows))
        status, detail = self.get(f"/api/sanitation/establishments/{self.first.pk}/")
        self.assertEqual((status, set(detail)), (200, WEB_KEYS))
        self.assertNotIn("tourism", json.dumps(rows) + json.dumps(detail))
