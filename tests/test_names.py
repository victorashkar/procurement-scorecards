import unittest

from procurement import names
from tests.helpers import add_po, empty_db


class CleanTests(unittest.TestCase):
    def test_case_punctuation_suffix_and_abbreviation(self):
        for typed in ("Acme Manufacturing Inc", "ACME MFG", "acme mfg., LLC", " Acme  Mfg Co. Ltd"):
            self.assertEqual(names.clean(typed), "acme manufacturing")

    def test_suffix_word_inside_the_name_is_kept(self):
        self.assertEqual(names.clean("Co Pilot Supply Inc"), "co pilot supply")

    def test_a_name_that_is_only_a_suffix_survives(self):
        self.assertEqual(names.clean("Limited"), "limited")


class MatcherTests(unittest.TestCase):
    def setUp(self):
        self.matcher = names.NameMatcher([
            ("S1", "Harbor Supply Inc"), ("S2", "Harbor Materials LLC"), ("S3", "Delta Trading")])

    def test_exact_after_cleaning(self):
        self.assertEqual(self.matcher.match("HARBOR SUPPLY, LLC")[:2], ("S1", "exact"))

    def test_typo_is_linked(self):
        match = self.matcher.match("Harbor Suply")
        self.assertEqual(match[:2], ("S1", "similar"))
        self.assertLess(match.score, 1)

    def test_unknown_vendor_goes_to_review(self):
        self.assertIsNone(self.matcher.match("Corner Hardware").supplier_id)

    def test_tie_goes_to_review_instead_of_guessing(self):
        matcher = names.NameMatcher([("S1", "Delta North Supply"), ("S2", "Delta Morth Supply")])
        self.assertIsNone(matcher.match("Delta orth Supply").supplier_id)

    def test_two_master_records_with_same_clean_name_go_to_review(self):
        matcher = names.NameMatcher([("S1", "Acme Inc"), ("S2", "Acme LLC")])
        self.assertIsNone(matcher.match("Acme").supplier_id)

    def test_empty_master_list(self):
        self.assertIsNone(names.NameMatcher([]).match("Acme").supplier_id)


class LinkTests(unittest.TestCase):
    def test_po_lines_are_updated(self):
        conn = empty_db()
        self.addCleanup(conn.close)
        for line, typed in (("L1", "ACME STEEL"), ("L2", "Who Knows")):
            add_po(conn, line, supplier=None)
            conn.execute("UPDATE po_lines SET supplier_name = ? WHERE po_line_id = ?",
                         (typed, line))
        matches = names.link_po_lines(conn)
        linked = dict(conn.execute("SELECT po_line_id, supplier_id FROM po_lines").fetchall())
        self.assertEqual(linked, {"L1": "S1", "L2": None})
        self.assertEqual(matches["Who Knows"].method, "review")

    def test_update_uses_an_index_instead_of_scanning_every_line(self):
        conn = empty_db()
        self.addCleanup(conn.close)
        plan = conn.execute("EXPLAIN QUERY PLAN UPDATE po_lines SET supplier_id = 'S1' "
                            "WHERE supplier_name = 'x'").fetchall()
        self.assertIn("po_lines_by_typed_name", plan[0]["detail"])


if __name__ == "__main__":
    unittest.main()
