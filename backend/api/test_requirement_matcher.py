"""SAN-28 B4a: the one requirement-name matcher shared by the validator and the requirement state."""
from django.test import SimpleTestCase

from api.services.requirements import match_rows_to_catalogue


class RequirementMatcherTests(SimpleTestCase):
    def match(self, catalogue, rows):
        result = match_rows_to_catalogue(catalogue, rows)
        return result.matches, result.unmatched

    def test_exact_names_match_in_catalogue_order(self):
        rows = [("Bravo", True), ("Alpha", False)]
        self.assertEqual(self.match(["Alpha", "Bravo"], rows),
                         ([("Alpha", False), ("Bravo", True)], []))

    def test_surrounding_whitespace_is_ignored_on_both_sides(self):
        self.assertEqual(self.match([" Alpha ", "Bravo"], [("Alpha", True), ("\tBravo ", True)]),
                         ([("Alpha", True), ("\tBravo ", True)], []))

    def test_inner_whitespace_is_significant(self):
        self.assertEqual(self.match(["Two  spaces"], [("Two spaces", True)]),
                         ([None], [("Two spaces", True)]))

    def test_case_is_significant(self):
        self.assertEqual(self.match(["Alpha"], [("alpha", True)]), ([None], [("alpha", True)]))

    def test_case_is_not_folded(self):
        self.assertEqual(self.match(["Straße"], [("STRASSE", True)]),
                         ([None], [("STRASSE", True)]))

    def test_repeats_pair_in_saved_order(self):
        rows = [("Alpha", False), ("Alpha", True)]
        self.assertEqual(self.match(["Alpha", " Alpha "], rows),
                         ([("Alpha", False), ("Alpha", True)], []))

    def test_each_repeat_needs_its_own_row(self):
        self.assertEqual(self.match(["Alpha", " Alpha "], [("Alpha", True)]),
                         ([("Alpha", True), None], []))

    def test_surplus_repeats_are_unmatched_in_saved_order(self):
        rows = [("Alpha", False), ("Alpha ", True), (" Alpha", False)]
        self.assertEqual(self.match(["Alpha"], rows),
                         ([("Alpha", False)], [("Alpha ", True), (" Alpha", False)]))

    def test_identical_rows_are_counted_separately(self):
        self.assertEqual(self.match(["Alpha"], [("Alpha", True), ("Alpha", True)]),
                         ([("Alpha", True)], [("Alpha", True)]))

    def test_retired_rows_are_unmatched_in_saved_order(self):
        rows = [("Old two", True), ("Alpha", True), ("Old one", False)]
        self.assertEqual(self.match(["Alpha"], rows),
                         ([("Alpha", True)], [("Old two", True), ("Old one", False)]))

    def test_new_requirements_have_no_match(self):
        self.assertEqual(self.match(["Alpha", "New"], [("Alpha", True)]),
                         ([("Alpha", True), None], []))

    def test_an_unchecked_row_is_still_a_match(self):
        self.assertEqual(self.match(["Alpha"], [("Alpha", False)]), ([("Alpha", False)], []))

    def test_whitespace_only_names_are_kept(self):
        self.assertEqual(self.match(["  "], [(" ", True)]), ([(" ", True)], []))

    def test_rows_may_carry_only_a_name(self):
        self.assertEqual(self.match(["Alpha"], [("Alpha",), ("Retired",)]),
                         ([("Alpha",)], [("Retired",)]))

    def test_no_rows(self):
        self.assertEqual(self.match(["Alpha", "Bravo"], []), ([None, None], []))

    def test_no_catalogue(self):
        self.assertEqual(self.match([], [("Alpha", True)]), ([], [("Alpha", True)]))

    def test_one_shot_iterables_are_accepted_and_inputs_are_not_changed(self):
        catalogue, rows = ["Alpha"], [(" Alpha ", True), ("Retired", False)]
        self.assertEqual(self.match(iter(catalogue), iter(rows)),
                         ([(" Alpha ", True)], [("Retired", False)]))
        self.assertEqual((catalogue, rows), (["Alpha"], [(" Alpha ", True), ("Retired", False)]))
