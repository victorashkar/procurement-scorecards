import unittest

from procurement import cost_ratio
from tests.helpers import add_invoice, add_po, add_receipt, empty_db

YEAR = ("2025-01-01", "2025-12-31")


class RateTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def rating(self, supplier="S1", **costs):
        costs = cost_ratio.DEFAULTS._replace(**costs)
        ratings = cost_ratio.rate(self.conn, *YEAR, costs=costs)
        return next(r for r in ratings if r.supplier_id == supplier)

    def test_every_cost_by_hand(self):
        # Three lines of 100 x $10 = $3,000.
        add_po(self.conn, "L1")  # 8 units rejected: 8 x 10 x 0.5 = $40
        add_receipt(self.conn, "L1", rejected=8)
        add_po(self.conn, "L2")  # late: $150
        add_receipt(self.conn, "L2", received="2025-02-02")
        add_po(self.conn, "L3")  # billed 10% too high: $60
        add_receipt(self.conn, "L3")
        add_invoice(self.conn, "L3", price=1100)
        rating = self.rating()
        self.assertEqual((rating.purchases, rating.reject_cost, rating.late_cost,
                          rating.invoice_cost), (3000, 40, 150, 60))
        self.assertAlmostEqual(rating.spi, 3250 / 3000)

    def test_no_mistakes_is_one(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1")
        self.assertEqual(self.rating().spi, 1.0)

    def test_two_problems_on_one_invoice_are_one_bad_invoice(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", quantity=90)
        add_invoice(self.conn, "L1", quantity=100, price=1100)
        self.assertEqual(self.rating().invoice_cost, 60)

    def test_never_delivered_is_one_late_line(self):
        add_po(self.conn, "L1")
        self.assertEqual(self.rating().late_cost, 150)

    def test_service_without_receipt_is_not_late(self):
        add_po(self.conn, "L1", item="I3")
        self.assertEqual(self.rating().late_cost, 0)

    def test_split_delivery_counts_the_line_once(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", quantity=50, received="2025-02-02")
        add_receipt(self.conn, "L1", quantity=50, received="2025-02-09", rejected=2)
        rating = self.rating()
        self.assertEqual((rating.lines, rating.purchases, rating.late_cost, rating.reject_cost),
                         (1, 1000, 150, 10))

    def test_the_same_mistake_weighs_more_on_a_small_order(self):
        add_po(self.conn, "L1", supplier="S1", quantity=1)
        add_po(self.conn, "L2", supplier="S2", quantity=1000)
        self.assertEqual(self.rating("S1").spi, 16.0)
        self.assertEqual(self.rating("S2").spi, 1.015)

    def test_free_goods_have_no_ratio_and_come_last(self):
        add_po(self.conn, "L1", supplier="S1", price=0)
        add_po(self.conn, "L2", supplier="S2")
        self.assertEqual([r.spi for r in cost_ratio.rate(self.conn, *YEAR)], [1.15, None])


class RankTests(unittest.TestCase):
    def test_same_reverse_and_one_swap(self):
        self.assertEqual(cost_ratio.rank_agreement("abcd", "abcd"), 1)
        self.assertEqual(cost_ratio.rank_agreement("abcd", "dcba"), -1)
        # One swap of neighbours: 1 - 6 x 2 / (4 x 15) = 0.8
        self.assertAlmostEqual(cost_ratio.rank_agreement("abcd", "bacd"), 0.8)

    def test_one_supplier_cannot_be_compared(self):
        self.assertIsNone(cost_ratio.rank_agreement("a", "a"))


if __name__ == "__main__":
    unittest.main()
