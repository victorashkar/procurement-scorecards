import unittest

from procurement import scorecard, trend
from tests.helpers import add_po, add_receipt, empty_db


class QuarterTests(unittest.TestCase):
    def names(self, start, end):
        return [name for name, _, _ in trend.quarters(start, end)]

    def test_calendar_quarters_over_a_year_end(self):
        self.assertEqual(trend.quarters("2024-10-01", "2025-03-31"), [
            ("2024 Q4", "2024-10-01", "2024-12-31"), ("2025 Q1", "2025-01-01", "2025-03-31")])

    def test_only_whole_quarters(self):
        self.assertEqual(self.names("2024-01-02", "2024-12-30"), ["2024 Q2", "2024 Q3"])
        self.assertEqual(self.names("2024-02-01", "2024-03-31"), [])

    def test_two_years_have_eight(self):
        self.assertEqual(len(self.names("2024-01-01", "2025-12-31")), 8)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        # One line per quarter: on time, none, late.
        add_po(self.conn, "L1", ordered="2025-01-01", promised="2025-01-31")
        add_receipt(self.conn, "L1", received="2025-01-31")
        add_po(self.conn, "L2", ordered="2025-07-01", promised="2025-07-31")
        add_receipt(self.conn, "L2", received="2025-08-05")

    def history(self, **settings):
        return trend.by_supplier(self.conn, "2025-01-01", "2025-09-30", **settings)["S1"]

    def test_score_per_quarter_with_a_gap(self):
        first, second, third = self.history()
        self.assertEqual((first.score, second.score, second.lines), (100.0, None, 0))
        # On time 0 of 30 points; quality 25 and fill 15 are full.
        self.assertAlmostEqual(third.score, 100 * 40 / 70)

    def test_same_score_as_a_scorecard_of_that_quarter(self):
        (card,) = scorecard.build(self.conn, "2025-07-01", "2025-09-30")
        self.assertEqual(self.history()[2].score, card.score)

    def test_drop_skips_the_empty_quarter(self):
        self.assertAlmostEqual(trend.drop(self.history()), 100 - 100 * 40 / 70)

    def test_quarter_with_too_few_lines_has_no_score(self):
        self.assertEqual([q.score for q in self.history(min_lines=2)], [None, None, None])
        self.assertIsNone(trend.drop(self.history(min_lines=2)))

    def test_small_drop_is_no_warning(self):
        history = [trend.QuarterScore("a", 80.0, 9), trend.QuarterScore("b", 71.0, 9)]
        self.assertIsNone(trend.drop(history))


if __name__ == "__main__":
    unittest.main()
