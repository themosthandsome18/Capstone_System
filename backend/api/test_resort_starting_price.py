"""T1: a destination's STARTING PRICE (pesos). One optional number: empty means "not set" (null), never 0.

Staff write it on the destination form (PUT/PATCH/POST /api/resorts/); the visitor's phone reads it from the tourism bootstrap and
the destination list. Synthetic data only.
"""
from decimal import Decimal

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from .models import ROLE_ADMIN, ROLE_TOURISM, Resort
from .serializers import ResortSerializer
from .test_destination_accuracy import make_resort
from .test_resort_staff_role import client_of, make_user
from .tests import ensure_test_reference_tables


@override_settings(USE_SEED_DATA=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class StartingPriceBase(TestCase):
    def setUp(self):
        cache.clear()
        ensure_test_reference_tables()
        Resort.objects.all().delete()
        self.resort = make_resort(1, "Cove Alpha")
        self.admin = client_of(make_user("boss", ROLE_ADMIN))
        self.office = client_of(make_user("office", ROLE_TOURISM))

    def patch(self, value, client=None):
        return (client or self.admin).patch(f"/api/resorts/{self.resort.resort_id}/", {"starting_price": value}, format="json")


class ModelTests(StartingPriceBase):
    def test_a_new_destination_has_no_starting_price(self):
        self.assertIsNone(Resort.objects.get(pk=1).starting_price)

    def test_the_column_is_nullable_numeric_with_two_decimals(self):
        field = Resort._meta.get_field("starting_price")
        self.assertTrue(field.null and field.blank)
        self.assertEqual((field.max_digits, field.decimal_places), (10, 2))
        self.assertFalse(field.has_default())

    def test_the_model_refuses_a_negative_price(self):
        field = Resort._meta.get_field("starting_price")
        with self.assertRaises(ValidationError):
            field.clean(Decimal("-1"), self.resort)

    def test_the_model_takes_zero_and_a_normal_price(self):
        field = Resort._meta.get_field("starting_price")
        for value in (Decimal("0"), Decimal("1500.00"), None):
            field.clean(value, self.resort)


class SerializerTests(StartingPriceBase):
    def test_the_key_is_in_the_answer_and_is_null_when_not_set(self):
        self.assertIn("starting_price", ResortSerializer(self.resort).data)
        self.assertIsNone(ResortSerializer(self.resort).data["starting_price"])

    def test_a_saved_price_comes_back(self):
        self.resort.starting_price = Decimal("1500.50")
        self.resort.save()
        self.assertEqual(Decimal(str(ResortSerializer(self.resort).data["starting_price"])), Decimal("1500.50"))

    def test_staff_can_set_a_price(self):
        response = self.patch(1500)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Resort.objects.get(pk=1).starting_price, Decimal("1500.00"))
        self.assertEqual(Decimal(str(response.json()["starting_price"])), Decimal("1500.00"))

    def test_the_tourism_office_can_set_a_price_too(self):
        self.assertEqual(self.patch("2,0".replace(",", ""), self.office).status_code, 200)

    def test_empty_text_and_null_clear_the_price_to_null_never_to_zero(self):
        self.patch(900)
        for empty in ("", None, "   "):
            self.patch(900)
            response = self.patch(empty)
            self.assertEqual(response.status_code, 200, (empty, response.content))
            self.assertIsNone(Resort.objects.get(pk=1).starting_price, empty)
            self.assertIsNone(response.json()["starting_price"])

    def test_zero_is_a_price_and_stays_zero(self):
        self.assertEqual(self.patch(0).status_code, 200)
        self.assertEqual(Resort.objects.get(pk=1).starting_price, Decimal("0.00"))

    def test_a_negative_price_is_a_400_with_a_clear_message(self):
        response = self.patch(-5)
        self.assertEqual(response.status_code, 400)
        message = " ".join(response.json()["starting_price"])
        self.assertIn("0", message)
        self.assertIsNone(Resort.objects.get(pk=1).starting_price)

    def test_more_than_two_decimals_is_a_400(self):
        response = self.patch("10.999")
        self.assertEqual(response.status_code, 400)
        self.assertIn("starting_price", response.json())
        self.assertIsNone(Resort.objects.get(pk=1).starting_price)

    def test_two_decimals_are_fine(self):
        self.assertEqual(self.patch("10.99").status_code, 200)
        self.assertEqual(Resort.objects.get(pk=1).starting_price, Decimal("10.99"))

    def test_text_that_is_not_a_number_is_a_400(self):
        self.assertEqual(self.patch("abc").status_code, 400)

    def test_a_price_too_big_for_the_column_is_a_400_not_a_500(self):
        self.assertEqual(self.patch("100000000").status_code, 400)

    def test_a_patch_that_leaves_the_price_out_keeps_it(self):
        self.patch(750)
        response = self.admin.patch("/api/resorts/1/", {"short_description": "new"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Resort.objects.get(pk=1).starting_price, Decimal("750.00"))


class PublicEndpointTests(StartingPriceBase):
    def setUp(self):
        super().setUp()
        self.resort.starting_price = Decimal("1500.00")
        self.resort.save()
        make_resort(2, "Cove Bravo")

    def test_the_mobile_tourism_bootstrap_carries_the_price_and_null(self):
        response = self.client.get("/api/mobile/tourism/bootstrap/")
        self.assertEqual(response.status_code, 200)
        rows = {row["resort_id"]: row for row in response.json()["destinations"]}
        self.assertEqual(Decimal(str(rows[1]["starting_price"])), Decimal("1500.00"))
        self.assertIn("starting_price", rows[2])
        self.assertIsNone(rows[2]["starting_price"])

    def test_the_resort_list_for_staff_carries_it(self):
        rows = {row["resort_id"]: row for row in self.admin.get("/api/resorts/").json()}
        self.assertEqual(Decimal(str(rows[1]["starting_price"])), Decimal("1500.00"))
