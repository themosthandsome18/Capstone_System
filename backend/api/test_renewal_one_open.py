"""One open renewal per establishment and permit type; filing and releasing use only given values."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import ActivityLog, SanitaryBusinessType, SanitaryEstablishment, SanitaryPermitRenewal, UserProfile
from .services.sanitation import add_one_year

LIST = "/api/sanitation/renewals/"
CODE = "renewal_already_open"
OPEN_STAGES = ("notice_sent", "application_filed", "requirements_review", "inspection_scheduled",
               "payment_pending", "approved", "lapsed")


@override_settings(USE_SEED_DATA=False)
class Fixture(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("synthetic_one_open_staff")
        UserProfile.objects.create(user=user, role="sanitation")
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        self.today = timezone.localdate()
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic one-open type")
        self.record = self.establishment("Synthetic one")
        self.count = 0

    def establishment(self, name):
        return SanitaryEstablishment.objects.create(
            business_name=name, owner_name="Synthetic owner", business_type=self.kind, barangay="Abo-abo",
            address="Synthetic address", has_permit=True, permit_number="SYN-SAN-1",
            permit_expiry_date=date(2026, 12, 31), permit_status="active")

    def renewal(self, stage="application_filed", permit_type="Sanitary Permit", number="SYN-SAN-1", record=None):
        self.count += 1
        return SanitaryPermitRenewal.objects.create(
            renewal_id=f"SYN-OPEN-{self.count}", establishment=record or self.record, permit_number=number,
            permit_type=permit_type, expiration_date=self.today + timedelta(days=20), stage=stage)

    def file(self, **extra):
        payload = {"establishment": self.record.pk, "permit_number": "SYN-SAN-1",
                   "expiration_date": "2027-03-01", "stage": "application_filed", **extra}
        return self.client.post(LIST, {k: v for k, v in payload.items() if v is not None}, format="json")

    def permit(self):
        return SanitaryEstablishment.objects.values(
            "has_permit", "permit_number", "permit_issued_date", "permit_expiry_date", "permit_status"
        ).get(pk=self.record.pk)

    def assert_blocked(self, existing, **extra):
        rows, audit, permit = list(SanitaryPermitRenewal.objects.values()), ActivityLog.objects.count(), self.permit()
        response = self.file(**extra)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual((response.data["code"], response.data["existing_renewal_id"], response.data["existing_renewal"]),
                         (CODE, existing.renewal_id, existing.pk))
        self.assertIn(existing.renewal_id, response.data["detail"])
        self.assertEqual(list(SanitaryPermitRenewal.objects.values()), rows)
        self.assertEqual((ActivityLog.objects.count(), self.permit()), (audit, permit))


class OneOpenRenewalTests(Fixture):
    def test_every_stage_but_released_blocks_a_second_filing(self):
        for stage in OPEN_STAGES:
            with self.subTest(stage=stage):
                SanitaryPermitRenewal.objects.all().delete()
                self.assert_blocked(self.renewal(stage))

    def test_released_history_allows_a_new_filing_and_that_one_then_blocks(self):
        self.renewal("released")
        self.renewal("released")
        response = self.file()
        self.assertEqual(response.status_code, 201, response.content)
        self.assert_blocked(SanitaryPermitRenewal.objects.get(pk=response.data["id"]))

    def test_filing_as_released_is_blocked_too(self):
        self.assert_blocked(self.renewal(), stage="released")

    def test_each_permit_type_has_its_own_open_renewal(self):
        sanitary = self.renewal()
        response = self.file(permit_type="Health Permit", permit_number="SYN-HEALTH")
        self.assertEqual(response.status_code, 201, response.content)
        self.assert_blocked(SanitaryPermitRenewal.objects.get(pk=response.data["id"]), permit_type="health permit")
        self.assert_blocked(sanitary, permit_type="  SANITARY PERMIT ")
        self.assert_blocked(sanitary, permit_type=None)

    def test_another_establishment_is_not_affected(self):
        self.renewal(record=self.establishment("Synthetic two"))
        self.assertEqual(self.file().status_code, 201)

    def test_existing_duplicates_stay_and_the_newest_is_named(self):
        first, second = self.renewal(), self.renewal("requirements_review")
        self.assert_blocked(second)
        self.assertEqual(self.client.patch(f"{LIST}{first.pk}/", {"action": "advance_stage"}, format="json").status_code, 200)
        self.assertEqual(SanitaryPermitRenewal.objects.count(), 2)

    def test_a_lapsed_renewal_can_still_reach_released_through_the_stages(self):
        renewal = self.renewal("lapsed")
        for _ in range(5):
            response = self.client.patch(f"{LIST}{renewal.pk}/", {"action": "advance_stage"}, format="json")
            self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["stage"], "released")


class OnlyGivenValuesTests(Fixture):
    def test_a_filing_without_a_permit_number_or_expiry_date_is_refused(self):
        for missing in ({"permit_number": None}, {"permit_number": "   "}, {"expiration_date": None},
                        {"expiration_date": ""}):
            with self.subTest(missing=missing):
                self.assertEqual(self.file(**missing).status_code, 400)
                self.assertFalse(SanitaryPermitRenewal.objects.exists())

    def test_release_writes_the_given_values(self):
        renewal = self.renewal(number="SYN-GIVEN")
        self.assertEqual(self.client.patch(f"{LIST}{renewal.pk}/", {"action": "mark_released"}, format="json").status_code, 200)
        self.assertEqual((self.permit()["permit_number"], self.permit()["permit_expiry_date"]),
                         ("SYN-GIVEN", add_one_year(renewal.expiration_date)))

    def test_release_of_a_renewal_without_a_number_keeps_the_recorded_one(self):
        for blank in ("", "   "):
            with self.subTest(blank=blank):
                SanitaryPermitRenewal.objects.all().delete()
                renewal = self.renewal(number=blank)
                self.assertEqual(self.client.patch(
                    f"{LIST}{renewal.pk}/", {"action": "mark_released"}, format="json").status_code, 200)
                self.assertEqual(self.permit()["permit_number"], "SYN-SAN-1")
