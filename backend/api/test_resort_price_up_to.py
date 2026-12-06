"""T2: a destination's PRICE RANGE: `price_up_to` ("Up to", pesos) beside `starting_price`. Optional; empty is null, never 0.

Rules: up_to needs a starting price ("Set a starting price first."); up_to may not be below it ("Must be at least the starting price."); equal is
allowed. A partial PATCH is checked against the STORED value of the other field. Synthetic data only.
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

NEEDS_START = "Set a starting price first."
AT_LEAST = "Must be at least the starting price."


@override_settings(USE_SEED_DATA=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Base(TestCase):
    def setUp(self):
        cache.clear()
        ensure_test_reference_tables()
        Resort.objects.all().delete()
        self.resort = make_resort(1, "Cove Alpha")
        self.admin = client_of(make_user("boss", ROLE_ADMIN))
        self.office = client_of(make_user("office", ROLE_TOURISM))

    def patch(self, body, client=None):
        return (client or self.admin).patch(f"/api/resorts/{self.resort.resort_id}/", body, format="json")

    def stored(self):
        row = Resort.objects.get(pk=1)
        return row.starting_price, row.price_up_to

    def messages(self, response):
        return " ".join(sum((v if isinstance(v, list) else [str(v)] for v in response.json().values()), []))


class ModelTests(Base):
    def test_a_new_destination_has_no_range(self):
        self.assertIsNone(Resort.objects.get(pk=1).price_up_to)

    def test_the_column_is_nullable_numeric_with_two_decimals_and_no_default(self):
        field = Resort._meta.get_field("price_up_to")
        self.assertTrue(field.null and field.blank)
        self.assertEqual((field.max_digits, field.decimal_places), (10, 2))
        self.assertFalse(field.has_default())

    def test_the_model_refuses_a_negative(self):
        with self.assertRaises(ValidationError):
            Resort._meta.get_field("price_up_to").clean(Decimal("-1"), self.resort)


class SerializerTests(Base):
    def test_the_key_is_in_the_answer_and_null_when_not_set(self):
        data = ResortSerializer(self.resort).data
        self.assertIn("price_up_to", data)
        self.assertIsNone(data["price_up_to"])

    def test_a_valid_range_is_saved_and_comes_back(self):
        response = self.patch({"starting_price": 1500, "price_up_to": 2000})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.stored(), (Decimal("1500.00"), Decimal("2000.00")))
        self.assertEqual(Decimal(str(response.json()["price_up_to"])), Decimal("2000.00"))

    def test_equal_is_allowed(self):
        self.assertEqual(self.patch({"starting_price": 1500, "price_up_to": 1500}).status_code, 200)
        self.assertEqual(self.stored(), (Decimal("1500.00"), Decimal("1500.00")))

    def test_up_to_below_the_start_is_400_with_the_message(self):
        response = self.patch({"starting_price": 1500, "price_up_to": 1499.99})
        self.assertEqual(response.status_code, 400)
        self.assertIn(AT_LEAST, self.messages(response))
        self.assertEqual(self.stored(), (None, None))

    def test_up_to_without_a_start_is_400_with_the_message(self):
        response = self.patch({"price_up_to": 2000})
        self.assertEqual(response.status_code, 400)
        self.assertIn(NEEDS_START, self.messages(response))
        self.assertEqual(self.stored(), (None, None))

    def test_up_to_with_an_explicit_null_start_is_400(self):
        response = self.patch({"starting_price": None, "price_up_to": 2000})
        self.assertEqual(response.status_code, 400)
        self.assertIn(NEEDS_START, self.messages(response))

    def test_empty_text_and_null_clear_up_to_to_null_never_to_zero(self):
        for empty in ("", None, "   "):
            self.patch({"starting_price": 1500, "price_up_to": 2000})
            response = self.patch({"price_up_to": empty})
            self.assertEqual(response.status_code, 200, (empty, response.content))
            self.assertEqual(self.stored(), (Decimal("1500.00"), None), empty)
            self.assertIsNone(response.json()["price_up_to"])

    def test_both_can_be_cleared_together(self):
        self.patch({"starting_price": 1500, "price_up_to": 2000})
        response = self.patch({"starting_price": None, "price_up_to": None})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.stored(), (None, None))

    def test_zero_start_and_zero_up_to_are_prices(self):
        self.assertEqual(self.patch({"starting_price": 0, "price_up_to": 0}).status_code, 200)
        self.assertEqual(self.stored(), (Decimal("0.00"), Decimal("0.00")))

    def test_the_field_checks_of_starting_price_apply_to_up_to_too(self):
        self.patch({"starting_price": 100})
        for value, word in ((-5, "below 0"), ("10.999", "2 decimal"), ("abc", "number"), ("100000000", "too large")):
            with self.subTest(value=value):
                response = self.patch({"price_up_to": value})
                self.assertEqual(response.status_code, 400)
                self.assertIn(word, self.messages(response))
        self.assertEqual(self.stored(), (Decimal("100.00"), None))

    # A partial PATCH is checked against what is STORED for the other field.
    def test_patch_up_to_alone_is_checked_against_the_stored_start(self):
        self.patch({"starting_price": 1500})
        self.assertEqual(self.patch({"price_up_to": 1400}).status_code, 400)
        self.assertEqual(self.patch({"price_up_to": 1500}).status_code, 200)
        self.assertEqual(self.patch({"price_up_to": 1600}).status_code, 200)
        self.assertEqual(self.stored(), (Decimal("1500.00"), Decimal("1600.00")))

    def test_patch_start_alone_is_checked_against_the_stored_up_to(self):
        self.patch({"starting_price": 1500, "price_up_to": 2000})
        response = self.patch({"starting_price": 2500})
        self.assertEqual(response.status_code, 400)
        self.assertIn(AT_LEAST, self.messages(response))
        self.assertEqual(self.patch({"starting_price": 2000}).status_code, 200)
        self.assertEqual(self.patch({"starting_price": 1000}).status_code, 200)
        self.assertEqual(self.stored(), (Decimal("1000.00"), Decimal("2000.00")))

    def test_clearing_only_the_start_while_up_to_is_stored_is_400(self):
        self.patch({"starting_price": 1500, "price_up_to": 2000})
        response = self.patch({"starting_price": None})
        self.assertEqual(response.status_code, 400)
        self.assertIn(NEEDS_START, self.messages(response))
        self.assertEqual(self.stored(), (Decimal("1500.00"), Decimal("2000.00")))

    def test_a_patch_that_leaves_both_out_keeps_both(self):
        self.patch({"starting_price": 1500, "price_up_to": 2000})
        self.assertEqual(self.patch({"short_description": "new"}).status_code, 200)
        self.assertEqual(self.stored(), (Decimal("1500.00"), Decimal("2000.00")))

    def test_a_stored_pair_that_is_already_consistent_does_not_block_other_edits(self):
        Resort.objects.filter(pk=1).update(starting_price=Decimal("10"), price_up_to=Decimal("20"))
        self.assertEqual(self.patch({"location": "Elsewhere"}).status_code, 200)


class StaffEndpointRoundTrip(Base):
    def test_admin_put_style_full_payload_round_trip(self):
        body = {"starting_price": "1500.00", "price_up_to": "2000.00"}
        self.assertEqual(self.patch(body).status_code, 200)
        read = self.admin.get("/api/resorts/1/").json()
        self.assertEqual((Decimal(str(read["starting_price"])), Decimal(str(read["price_up_to"]))), (Decimal("1500"), Decimal("2000")))
        listed = {row["resort_id"]: row for row in self.admin.get("/api/resorts/").json()}
        self.assertEqual(Decimal(str(listed[1]["price_up_to"])), Decimal("2000"))

    def test_the_tourism_office_can_set_a_range(self):
        self.assertEqual(self.patch({"starting_price": 100, "price_up_to": 300}, self.office).status_code, 200)
        self.assertEqual(self.stored(), (Decimal("100.00"), Decimal("300.00")))


class PublicEndpointTests(Base):
    def setUp(self):
        super().setUp()
        self.resort.starting_price = Decimal("1500.00")
        self.resort.price_up_to = Decimal("2000.00")
        self.resort.save()
        make_resort(2, "Cove Bravo")

    def test_the_mobile_bootstrap_carries_the_key_with_a_value_and_with_null(self):
        response = self.client.get("/api/mobile/tourism/bootstrap/")
        self.assertEqual(response.status_code, 200)
        rows = {row["resort_id"]: row for row in response.json()["destinations"]}
        self.assertEqual(Decimal(str(rows[1]["price_up_to"])), Decimal("2000.00"))
        self.assertIn("price_up_to", rows[2])
        self.assertIsNone(rows[2]["price_up_to"])

    def test_the_mobile_destination_detail_carries_it(self):
        response = self.client.get("/api/mobile/tourism/destinations/1/")
        self.assertEqual(response.status_code, 200)
        row = response.json().get("destination", response.json())
        self.assertEqual(Decimal(str(row["price_up_to"])), Decimal("2000.00"))
