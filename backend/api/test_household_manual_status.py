"""Household status chosen by staff (client decision, 2026-12-05; no migration).

- A status sent on create or update (good_standing / for_completion / violation) is saved exactly as
  given, whatever the survey answers are.
- No status sent (the mobile APKs 1.2.6 / 1.2.7 and older): a NEW household still gets the status the
  server has always computed from the answers (rule below).
- Editing other fields without a status keeps the stored status.
- Any other value is 400 and nothing is written. Permissions are unchanged.

The old server rule (HouseholdSanitationRecord.save):
  violation      when toilet is None or waste is Dumped;
  otherwise a score = toilet (Water-Sealed 3, Pour-Flush 2, Pit Latrine 1) + water (Level III 3,
  Level II 2, Level I 1) + waste (Collected 3, Composted 2, Burned 1):
  7-9 -> good_standing (for_completion when the toilet is a Pit Latrine), 4-6 -> for_completion,
  below 4 -> violation.
Real loopback HTTP, synthetic data only.
"""
import itertools
import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import Barangay, HouseholdSanitationRecord, UserProfile

TOILETS = ("water_sealed", "pour_flush", "pit_latrine", "none")
WATER = ("level_1", "level_2", "level_3")
WASTE = ("collected", "composted", "burned", "dumped")
STATUSES = ("good_standing", "for_completion", "violation")
WEB = "/api/households/records/"
MOBILE = "/api/mobile/sanitation/household-surveys/"


def old_rule(toilet, water, waste):
    """The rule the server has always applied (written out independently of the code)."""
    if toilet == "none" or waste == "dumped":
        return "violation"
    score = ({"water_sealed": 3, "pour_flush": 2, "pit_latrine": 1}[toilet]
             + {"level_3": 3, "level_2": 2, "level_1": 1}[water]
             + {"collected": 3, "composted": 2, "burned": 1}[waste])
    if score >= 7:
        return "for_completion" if toilet == "pit_latrine" else "good_standing"
    if score >= 4:
        return "for_completion"
    return "violation"


@override_settings(USE_SEED_DATA=False)
class HouseholdManualStatusHTTPTests(LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        caches["throttle"].clear()
        Barangay.objects.get_or_create(name="Daungan")
        self.tokens = {}
        for name, role, kind in (("office", "sanitation", "office"), ("surveyor", "sanitation", "household_surveyor"),
                                 ("tourism", "tourism", "")):
            user = User.objects.create_user(f"syn_hhs_{name}")
            UserProfile.objects.update_or_create(user=user, defaults={"role": role, "sanitation_account_type": kind})
            self.tokens[name] = Token.objects.create(user=user).key
        self.count = 0

    def http(self, method, path, body=None, user="office"):
        headers = {"Content-Type": "application/json"}
        if user:
            headers["Authorization"] = "Token " + self.tokens[user]
        request = Request(self.live_server_url + path, method=method, headers=headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)

    def answers(self, toilet, water, waste, **extra):
        self.count += 1
        body = {"household_head": "Synthetic Head", "barangay": "Daungan", "toilet_type": toilet,
                "water_level": water, "waste_disposal": waste, "household_code": f"SYN-HHS-{self.count:04d}", **extra}
        if toilet in ("water_sealed", "pour_flush"):
            body["septic_tank_type"] = "vault_sealed"
        return body

    def stored(self, pk):
        return HouseholdSanitationRecord.objects.get(pk=pk).status

    def test_old_rule_sanity(self):
        self.assertEqual(old_rule("water_sealed", "level_1", "collected"), "good_standing")
        self.assertEqual(old_rule("pit_latrine", "level_3", "collected"), "for_completion")
        self.assertEqual(old_rule("water_sealed", "level_3", "burned"), "good_standing")
        self.assertEqual(old_rule("pour_flush", "level_2", "burned"), "for_completion")
        self.assertEqual(old_rule("pit_latrine", "level_1", "burned"), "violation")
        self.assertEqual(old_rule("water_sealed", "level_3", "dumped"), "violation")

    def test_a_chosen_status_is_saved_exactly_for_every_combination_web_and_mobile(self):
        for n, (toilet, water, waste) in enumerate(itertools.product(TOILETS, WATER, WASTE)):
            computed = old_rule(toilet, water, waste)
            for path, user in ((WEB, "office"), (MOBILE, "surveyor")):
                # Every status the rule would NOT choose, plus the one it would.
                for chosen in STATUSES:
                    with self.subTest(path=path, answers=(toilet, water, waste), chosen=chosen):
                        status, body = self.http("POST", path, self.answers(toilet, water, waste, status=chosen), user)
                        self.assertEqual(status, 201, body)
                        self.assertEqual((body["status"], self.stored(body["id"])), (chosen, chosen))
            self.assertIn(computed, STATUSES)

    def test_omitted_status_is_computed_as_before_for_every_combination(self):
        for toilet, water, waste in itertools.product(TOILETS, WATER, WASTE):
            expected = old_rule(toilet, water, waste)
            for path, user in ((WEB, "office"), (MOBILE, "surveyor")):
                with self.subTest(path=path, answers=(toilet, water, waste)):
                    status, body = self.http("POST", path, self.answers(toilet, water, waste), user)
                    self.assertEqual(status, 201, body)
                    self.assertEqual((body["status"], self.stored(body["id"])), (expected, expected))

    def test_an_edit_without_a_status_keeps_the_stored_status(self):
        status, body = self.http("POST", WEB, self.answers("water_sealed", "level_3", "collected", status="violation"))
        self.assertEqual((status, body["status"]), (201, "violation"))
        pk, code = body["id"], body["household_code"]
        # PATCH of the answers (the old rule would now say good_standing): kept.
        status, body = self.http("PATCH", f"{WEB}{pk}/", {"waste_disposal": "composted"})
        self.assertEqual((status, body["status"], self.stored(pk)), (200, "violation", "violation"))
        # PUT of the whole form without a status: kept.
        full = self.answers("pour_flush", "level_2", "composted")
        full["household_code"] = code
        status, body = self.http("PUT", f"{WEB}{pk}/", full)
        self.assertEqual((status, self.stored(pk)), (200, "violation"))
        # The old app's upsert (same household code, no status): kept.
        status, body = self.http("POST", MOBILE, {**self.answers("none", "level_1", "dumped"), "household_code": code},
                                 "surveyor")
        self.assertEqual((status, self.stored(pk)), (201, "violation"))
        # A new status is saved.
        status, body = self.http("PATCH", f"{WEB}{pk}/", {"status": "good_standing"})
        self.assertEqual((status, body["status"], self.stored(pk)), (200, "good_standing", "good_standing"))
        status, body = self.http("PATCH", f"{WEB}{pk}/", {"remarks": "Synthetic note"})
        self.assertEqual((status, self.stored(pk)), (200, "good_standing"))

    def test_an_invalid_status_is_400_and_nothing_is_written(self):
        status, body = self.http("POST", WEB, self.answers("water_sealed", "level_3", "collected", status="for_completion"))
        pk = body["id"]
        before = list(HouseholdSanitationRecord.objects.order_by("pk").values())
        for bad in ("Good Standing", "unknown", "", None, 1, "upcoming"):
            for method, path, payload, user in (
                    ("POST", WEB, self.answers("water_sealed", "level_3", "collected", status=bad), "office"),
                    ("POST", MOBILE, self.answers("water_sealed", "level_3", "collected", status=bad), "surveyor"),
                    ("PATCH", f"{WEB}{pk}/", {"status": bad, "remarks": "changed"}, "office")):
                with self.subTest(bad=bad, method=method, path=path):
                    status, body = self.http(method, path, payload, user)
                    self.assertEqual(status, 400, body)
                    self.assertIn("status", body)
        self.assertEqual(list(HouseholdSanitationRecord.objects.order_by("pk").values()), before)

    def test_permissions_are_unchanged(self):
        body = self.answers("water_sealed", "level_3", "collected", status="violation")
        self.assertEqual(self.http("POST", WEB, body, None)[0], 401)
        self.assertEqual(self.http("POST", WEB, body, "tourism")[0], 403)
        self.assertEqual(self.http("POST", MOBILE, body, None)[0], 401)
        self.assertEqual(self.http("POST", MOBILE, body, "tourism")[0], 403)
        self.assertFalse(HouseholdSanitationRecord.objects.exists())
