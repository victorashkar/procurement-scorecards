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


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        for line, typed, quantity in (("L1", "Acme Stael Wrks", 10), ("L2", "Corner Shop", 90),
                                      ("L3", "Acme Stael Wrks", 20)):
            add_po(self.conn, line, supplier=None, quantity=quantity)
            self.conn.execute("UPDATE po_lines SET supplier_name = ? WHERE po_line_id = ?",
                              (typed, line))

    def linked(self):
        return [row[0] for row in
                self.conn.execute("SELECT supplier_id FROM po_lines ORDER BY po_line_id")]

    def test_queue_has_the_most_spend_first_and_the_closest_supplier_first(self):
        queue = names.review_queue(self.conn)
        self.assertEqual([(o.typed, o.lines, o.spend_cents) for o in queue],
                         [("Corner Shop", 1, 90000), ("Acme Stael Wrks", 2, 30000)])
        self.assertEqual(queue[1].candidates[0][1], "S1")

    def test_decision_links_every_line_with_the_name(self):
        names.decide(self.conn, "Acme Stael Wrks", "S1")
        self.assertEqual(self.linked(), ["S1", None, "S1"])
        self.assertEqual([o.typed for o in names.review_queue(self.conn)], ["Corner Shop"])

    def test_not_in_the_list_leaves_the_queue_but_stays_unlinked(self):
        names.decide(self.conn, "Corner Shop", None)
        self.assertEqual(self.linked(), [None, None, None])
        self.assertEqual([o.typed for o in names.review_queue(self.conn)], ["Acme Stael Wrks"])
        self.assertEqual([tuple(row) for row in names.decisions(self.conn)],
                         [("Corner Shop", None)])

    def test_decision_can_be_changed_and_undone(self):
        names.decide(self.conn, "Corner Shop", "S1")
        names.decide(self.conn, "Corner Shop", "S2")
        self.assertEqual(self.linked()[1], "S2")
        names.undo(self.conn, "Corner Shop")
        self.assertEqual(self.linked()[1], None)
        self.assertEqual(len(names.review_queue(self.conn)), 2)

    def test_unknown_name_supplier_or_decision(self):
        for wrong in (lambda: names.decide(self.conn, "Nobody", "S1"),
                      lambda: names.decide(self.conn, "Corner Shop", "S9"),
                      lambda: names.undo(self.conn, "Corner Shop")):
            with self.assertRaises(ValueError):
                wrong()


if __name__ == "__main__":
    unittest.main()
