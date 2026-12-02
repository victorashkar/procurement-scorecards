import unittest

from procurement import delivery, scorecard
from tests.helpers import add_po, add_receipt, empty_db

YEAR = ("2025-01-01", "2025-12-31")


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def measured(self):
        (row,) = delivery.by_supplier(self.conn, *YEAR)
        return row

    def test_four_measures_by_hand(self):
        # L1: 90 on the day, 10 a day late.            late, 90 units in time, in full
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", quantity=90, received="2025-01-31")
        add_receipt(self.conn, "L1", quantity=10, received="2025-02-01")
        # L2: all on time, 5 rejected.                  on time, 100 in time, not in full
        add_po(self.conn, "L2")
        add_receipt(self.conn, "L2", rejected=5)
        # L3: all on time and good.                     on time, in full, OTIF
        add_po(self.conn, "L3", quantity=200)
        add_receipt(self.conn, "L3", quantity=200)
        # L4: never arrived.                            late, 0 units, not in full
        add_po(self.conn, "L4")
        row = self.measured()
        self.assertEqual(row.lines, 4)
        self.assertEqual(row.on_time_lines, 2 / 4)
        self.assertAlmostEqual(row.on_time_units, (90 + 100 + 200 + 0) / 500)
        self.assertEqual(row.in_full, 2 / 4)
        self.assertEqual(row.otif, 1 / 4)

    def test_extra_units_do_not_count_above_the_order(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", quantity=300)
        add_po(self.conn, "L2")
        self.assertEqual(self.measured().on_time_units, 0.5)

    def test_otif_is_never_above_on_time_or_in_full(self):
        for n, (quantity, rejected, day) in enumerate(
                [(100, 0, "2025-01-20"), (100, 3, "2025-01-20"), (100, 0, "2025-02-20"),
                 (80, 0, "2025-01-20"), (120, 10, "2025-01-31")]):
            add_po(self.conn, f"L{n}")
            add_receipt(self.conn, f"L{n}", quantity=quantity, rejected=rejected, received=day)
        row = self.measured()
        self.assertLessEqual(row.otif, min(row.on_time_lines, row.in_full))
        self.assertEqual((row.on_time_lines, row.in_full, row.otif), (0.8, 0.6, 0.4))

    def test_by_line_agrees_with_the_scorecard(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", received="2025-02-03")
        add_po(self.conn, "L2")
        add_receipt(self.conn, "L2")
        add_po(self.conn, "L3", item="I3")  # a service is left out of both
        metrics = scorecard.measure(self.conn, *YEAR)["S1"]
        self.assertEqual(self.measured().on_time_lines, metrics["on_time"])
        self.assertEqual(self.measured().lines, 2)


if __name__ == "__main__":
    unittest.main()
