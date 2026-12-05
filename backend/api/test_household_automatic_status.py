"""Household status is AUTOMATIC again (owner decision before the defense; reverses the manual status
of a5f0a8b / 0042bf8; no migration).

- Every create and every update computes the status from the answers with the server rule
  (compute_household_status): Needs Assistance (`violation`) when the toilet is None or the waste is
  Dumped; otherwise a score of toilet (Water-Sealed 3, Pour-Flush 2, Pit Latrine 1) + water (Level III
  3, II 2, I 1) + waste (Collected 3, Composted 2, Burned 1): 7-9 Good Standing (For Compliance with a
  Pit Latrine), 4-6 For Compliance, below 4 Needs Assistance.
- A status sent by any client (web, staff app) is ignored, valid or not.
- Stored rows are not rewritten until they are edited.
- The web form's preview uses the same rule: the shared table householdStatusRule.fixture.json is
  checked here against the server and in the React tests against the web function.
Real loopback HTTP, synthetic data only.
"""
import itertools
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, SimpleTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import Barangay, HouseholdSanitationRecord, UserProfile, compute_household_status

TOILETS = ("water_sealed", "pour_flush", "pit_latrine", "none")
WATER = ("level_1", "level_2", "level_3")
WASTE = ("collected", "composted", "burned", "dumped")
STATUSES = ("good_standing", "for_completion", "violation")
WEB = "/api/households/records/"
MOBILE = "/api/mobile/sanitation/household-surveys/"
FIXTURE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "sanitation" / "pages" / "householdStatusRule.fixture.json"


def rule(toilet, water, waste):
    """The rule written out independently of the code."""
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


class SharedRuleTableTests(SimpleTestCase):
    """The web preview and the server never disagree: both are checked against one shared table."""

    def test_the_shared_table_matches_the_server_for_every_combination(self):
        table = json.loads(FIXTURE.read_text(encoding="utf-8"))
        combos = list(itertools.product(TOILETS, WATER, WASTE))
        self.assertEqual(len(table), len(combos))
        for row in table:
            with self.subTest(row=row):
                self.assertEqual(row["status"], compute_household_status(row["toilet_type"], row["water_level"],
                                                                         row["waste_disposal"]))
                self.assertEqual(row["status"], rule(row["toilet_type"], row["water_level"], row["waste_disposal"]))
        self.assertEqual({(r["toilet_type"], r["water_level"], r["waste_disposal"]) for r in table}, set(combos))


@override_settings(USE_SEED_DATA=False)
class HouseholdAutomaticStatusHTTPTests(LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        caches["throttle"].clear()
        Barangay.objects.get_or_create(name="Daungan")
        self.tokens = {}
        for name, role, kind in (("office", "sanitation", "office"), ("surveyor", "sanitation", "household_surveyor"),
                                 ("tourism", "tourism", "")):
            user = User.objects.create_user(f"syn_hha_{name}")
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
                "water_level": water, "waste_disposal": waste, "household_code": f"SYN-HHA-{self.count:04d}", **extra}
        if toilet in ("water_sealed", "pour_flush"):
            body["septic_tank_type"] = "vault_sealed"
        return body

    def stored(self, pk):
        return HouseholdSanitationRecord.objects.get(pk=pk).status

    def test_every_rule_branch_is_computed_on_create_web_and_mobile(self):
        for toilet, water, waste in itertools.product(TOILETS, WATER, WASTE):
            expected = rule(toilet, water, waste)
            for path, user in ((WEB, "office"), (MOBILE, "surveyor")):
                with self.subTest(path=path, answers=(toilet, water, waste)):
                    status, body = self.http("POST", path, self.answers(toilet, water, waste), user)
                    self.assertEqual(status, 201, body)
                    self.assertEqual((body["status"], self.stored(body["id"])), (expected, expected))

    def test_a_status_sent_by_a_client_is_ignored(self):
        for toilet, water, waste in (("water_sealed", "level_3", "collected"), ("none", "level_1", "dumped"),
                                     ("pit_latrine", "level_3", "collected")):
            expected = rule(toilet, water, waste)
            for sent in (*STATUSES, "Good Standing", "", None, "upcoming"):
                for path, user in ((WEB, "office"), (MOBILE, "surveyor")):
                    with self.subTest(sent=sent, path=path, answers=(toilet, water, waste)):
                        status, body = self.http("POST", path, self.answers(toilet, water, waste, status=sent), user)
                        self.assertEqual(status, 201, body)
                        self.assertEqual(self.stored(body["id"]), expected)

    def test_editing_the_answers_recomputes_and_a_sent_status_is_ignored_on_edit(self):
        status, body = self.http("POST", WEB, self.answers("water_sealed", "level_3", "collected"))
        pk, code = body["id"], body["household_code"]
        self.assertEqual(self.stored(pk), "good_standing")
        status, body = self.http("PATCH", f"{WEB}{pk}/", {"waste_disposal": "dumped"})
        self.assertEqual((status, body["status"], self.stored(pk)), (200, "violation", "violation"))
        status, body = self.http("PATCH", f"{WEB}{pk}/", {"status": "good_standing"})
        self.assertEqual((status, self.stored(pk)), (200, "violation"))
        status, body = self.http("PATCH", f"{WEB}{pk}/", {"waste_disposal": "burned", "status": "violation"})
        self.assertEqual((status, self.stored(pk)), (200, "good_standing"))  # 3 + 3 + 1 = 7
        full = self.answers("pit_latrine", "level_2", "composted")
        full["household_code"] = code
        status, body = self.http("PUT", f"{WEB}{pk}/", full)
        self.assertEqual((status, self.stored(pk)), (200, "for_completion"))  # 1 + 2 + 2 = 5
        # The staff app's upsert (same household code) recomputes too.
        status, body = self.http("POST", MOBILE, {**self.answers("none", "level_1", "collected"), "household_code": code},
                                 "surveyor")
        self.assertEqual((status, self.stored(pk)), (201, "violation"))

    def test_untouched_rows_keep_their_stored_status(self):
        record = HouseholdSanitationRecord.objects.create(
            household_code="SYN-HHA-LEGACY", household_head="Legacy", barangay="Daungan", toilet_type="water_sealed",
            water_level="level_3", waste_disposal="collected")
        HouseholdSanitationRecord.objects.filter(pk=record.pk).update(status="violation")  # a stored (older) value
        status, body = self.http("GET", f"{WEB}{record.pk}/")
        self.assertEqual((status, body["status"], self.stored(record.pk)), (200, "violation", "violation"))
        self.http("GET", WEB)
        self.assertEqual(self.stored(record.pk), "violation")
        status, body = self.http("PATCH", f"{WEB}{record.pk}/", {"remarks": "edited"})
        self.assertEqual((status, self.stored(record.pk)), (200, "good_standing"))

    def test_permissions_are_unchanged(self):
        body = self.answers("water_sealed", "level_3", "collected")
        self.assertEqual(self.http("POST", WEB, body, None)[0], 401)
        self.assertEqual(self.http("POST", WEB, body, "tourism")[0], 403)
        self.assertEqual(self.http("POST", MOBILE, body, None)[0], 401)
        self.assertEqual(self.http("POST", MOBILE, body, "tourism")[0], 403)
        self.assertFalse(HouseholdSanitationRecord.objects.exists())
