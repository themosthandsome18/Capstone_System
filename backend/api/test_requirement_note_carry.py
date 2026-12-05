"""Requirement notes persist across inspections.

On CREATE only, a checklist row without a note takes the note of the matching row of the
establishment's current finalized inspection, and only when PORTAL_REQUIREMENT_NOTES_FROM is a
valid timezone-aware moment at or before that inspection's finalized_at (older notes stay
private). ``notes_prefilled=true`` means the client showed the notes, so a blank was removed on
purpose. Synthetic data only.
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.models import SanitaryEstablishment, SanitaryInspection, UserProfile
from api.services.sanitation import build_requirement_state
from api.test_owner_requirement_state import KEY, Fixture

WEB = "/api/sanitation/inspections/"
MOBILE = "/api/mobile/sanitation/inspections/"
LONG_AGO = "2000-01-01T00:00:00+08:00"
NAMES = ["Requirement A", "Requirement B"]
OLD = ("  Old note A\n  second line  ", "Old note B")
UNUSABLE_CUTOFFS = ("", "   ", "not-a-date", "2026-11-30T01:20:00", "2026-11-30")


@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY=KEY, PORTAL_REQUIREMENT_NOTES_FROM=LONG_AGO)
class CarryFixture(Fixture, TestCase):
    def setUp(self):
        super().setUp()
        user = User.objects.create_user("synthetic_carry_staff")
        UserProfile.objects.update_or_create(user=user, defaults={"role": "sanitation"})
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)

    def source(self, notes=OLD, days_ago=2, names=NAMES, ticks=(True, False), **values):
        values.setdefault("finalized_at", timezone.now() - timedelta(days=days_ago))
        inspection = SanitaryInspection.objects.create(
            establishment=self.record, inspector_name="Synthetic", is_draft=False,
            inspection_date=self.today - timedelta(days=days_ago),
            findings="SOURCE FINDINGS", remarks="SOURCE REMARKS", **values)
        for name, tick, note in zip(names, ticks, notes):
            inspection.checklist_items.create(requirement_name=name, is_complied=tick, notes=note)
        return inspection

    def current(self):
        return (SanitaryInspection.objects.filter(establishment=self.record, is_draft=False)
                .order_by("-inspection_date", "-id").first())

    def create(self, notes=("", ""), url=WEB, draft=True, ticks=(True, False), names=NAMES, **extra):
        """POST a new inspection. A note of None is left out of its row."""
        rows = []
        for name, tick, note in zip(names, ticks, notes):
            row = {"requirement_name": name, "is_complied": tick}
            if note is not None:
                row["notes"] = note
            rows.append(row)
        current = self.current()
        body = {"establishment": self.record.pk, "inspection_date": self.today.isoformat(),
                "base_inspection_id": current.pk if current else None, "is_draft": draft,
                "checklist_items": rows, **extra}
        response = self.api.post(url, body, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return SanitaryInspection.objects.get(pk=response.data["id"])

    def patch(self, inspection, notes, draft=True):
        rows = []
        for row, note in zip(inspection.checklist_items.order_by("id"), notes):
            item = {"id": row.pk, "requirement_name": row.requirement_name, "is_complied": row.is_complied}
            if note is not None:
                item["notes"] = note
            rows.append(item)
        response = self.api.patch(f"{WEB}{inspection.pk}/", {"is_draft": draft, "checklist_items": rows},
                                  format="json")
        self.assertEqual(response.status_code, 200, response.data)
        inspection.refresh_from_db()
        return inspection

    @staticmethod
    def notes_of(inspection):
        return list(inspection.checklist_items.order_by("id").values_list("notes", flat=True))

    def staff_state(self):
        response = self.api.get(f"/api/sanitation/establishments/{self.record.pk}/requirement-state/")
        self.assertEqual(response.status_code, 200)
        return response.json()


class NoteCarryOnCreateTests(CarryFixture):
    def test_blank_or_omitted_notes_take_the_post_cutoff_note_on_web_and_mobile(self):
        self.source()
        for url in (WEB, MOBILE):
            for sent in (("", ""), (None, None)):
                with self.subTest(url=url, sent=sent):
                    self.assertEqual(self.notes_of(self.create(sent, url=url)), list(OLD))

    def test_a_direct_finalized_create_carries_too(self):
        self.source()
        self.assertEqual(self.notes_of(self.create(draft=False)), list(OLD))

    def test_a_sent_note_wins_and_whitespace_only_is_not_blank(self):
        self.source()
        self.assertEqual(self.notes_of(self.create(("New A", "  "))), ["New A", "  "])

    def test_a_source_finalized_exactly_at_the_cutoff_carries(self):
        source = self.source()
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=source.finalized_at.isoformat()):
            self.assertEqual(self.notes_of(self.create()), list(OLD))

    def test_nothing_is_carried_from_a_pre_cutoff_source(self):
        source = self.source()
        later = (source.finalized_at + timedelta(seconds=1)).isoformat()
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=later):
            self.assertEqual(self.notes_of(self.create()), ["", ""])

    def test_nothing_is_carried_when_the_cutoff_is_unset_or_invalid(self):
        self.source()
        for value in UNUSABLE_CUTOFFS:
            with self.subTest(value=value), self.settings(PORTAL_REQUIREMENT_NOTES_FROM=value):
                self.assertEqual(self.notes_of(self.create()), ["", ""])

    def test_nothing_is_carried_from_a_source_without_a_finalization_time(self):
        self.source(finalized_at=None)
        self.assertEqual(self.notes_of(self.create()), ["", ""])

    def test_only_the_current_finalized_inspection_is_the_source(self):
        self.source(days_ago=5)
        self.source(notes=("", "Newer B"), days_ago=1)
        # A draft never becomes a source.
        self.create(("Draft A", "Draft B"))
        self.assertEqual(self.notes_of(self.create()), ["", "Newer B"])

    def test_rows_match_by_the_existing_name_rule(self):
        self.source(names=["  Requirement A ", "Requirement B (old wording)"])
        self.assertEqual(self.notes_of(self.create()), [OLD[0], ""])

    def test_notes_prefilled_means_a_blank_was_removed(self):
        self.source()
        for url in (WEB, MOBILE):
            with self.subTest(url=url):
                created = self.create(("", None), url=url, notes_prefilled=True)
                self.assertEqual(self.notes_of(created), ["", ""])
        self.assertEqual(self.notes_of(self.create(notes_prefilled=False)), list(OLD))

    def test_a_draft_update_or_finalization_never_carries(self):
        self.source()
        draft = self.create(notes_prefilled=True)
        self.assertEqual(self.notes_of(self.patch(draft, ("", None))), ["", ""])
        self.assertEqual(self.notes_of(self.patch(draft, (None, ""), draft=False)), ["", ""])

    def test_a_note_removed_from_a_carried_draft_stays_removed(self):
        self.source()
        draft = self.create()
        final = self.patch(draft, ("", None), draft=False)
        self.assertEqual(self.notes_of(final), ["", OLD[1]])
        self.assertEqual(self.notes_of(self.create()), ["", OLD[1]])

    def test_findings_and_follow_up_are_never_carried(self):
        self.source()
        created = self.create()
        self.assertEqual((created.findings, created.remarks), ("", ""))
        self.assertEqual(self.notes_of(created), list(OLD))

    def test_ticks_and_compliance_are_the_same_with_and_without_the_carry(self):
        self.source()
        results = []
        for cutoff in ("", LONG_AGO):
            with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=cutoff):
                created = self.create(draft=False, ticks=(False, True))
            establishment = SanitaryEstablishment.objects.get(pk=self.record.pk)
            results.append((created.status_after_inspection, establishment.compliance_status,
                            list(created.checklist_items.order_by("id")
                                 .values_list("requirement_name", "is_complied")),
                            self.notes_of(created)))
            created.delete()
        self.assertEqual(results[0][:3], results[1][:3])
        self.assertEqual((results[0][3], results[1][3]), (["", ""], list(OLD)))

    def test_the_portal_shows_the_carried_note_on_the_new_current_inspection(self):
        source = self.source()
        caches["throttle"].clear()
        final = self.patch(self.create(), (None, None), draft=False)
        self.assertNotEqual(final.pk, source.pk)
        self.assertEqual(build_requirement_state(self.record)["base_inspection_id"], final.pk)
        self.assertEqual([item["note"] for item in self.public()["requirements"]], list(OLD))


class StaffRequirementStateNoteTests(CarryFixture):
    def test_staff_get_each_post_cutoff_note(self):
        self.source(notes=(OLD[0], ""))
        self.assertEqual([row["note"] for row in self.staff_state()["requirements"]], [OLD[0], None])

    def test_staff_get_no_note_from_a_pre_cutoff_source_or_without_a_usable_cutoff(self):
        source = self.source()
        later = (source.finalized_at + timedelta(seconds=1)).isoformat()
        for value in (later, *UNUSABLE_CUTOFFS):
            with self.subTest(value=value), self.settings(PORTAL_REQUIREMENT_NOTES_FROM=value):
                self.assertEqual([row["note"] for row in self.staff_state()["requirements"]], [None, None])

    def test_without_an_inspection_every_note_is_null(self):
        self.assertEqual([row["note"] for row in self.staff_state()["requirements"]], [None, None])

    def test_the_shared_state_and_the_portal_shape_are_unchanged(self):
        self.source()
        for row in build_requirement_state(self.record)["requirements"]:
            self.assertNotIn("note", row)
        self.assertNotIn("SOURCE ", str(self.staff_state()))
        items = self.public()["requirements"]
        self.assertEqual([set(item) for item in items], [{"name", "submitted", "note"}] * 2)
        self.assertEqual([item["note"] for item in items], list(OLD))
