import unittest

from procurement import matching, review, scorecard
from tests.helpers import add_contract, add_invoice, add_po, add_receipt, empty_db

YEAR = ("2025-01-01", "2025-12-31")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def raised(self, drop=None):
        problems = matching.match_all(self.conn)
        card = next(c for c in scorecard.build(self.conn, *YEAR, problems) if c.supplier_id == "S1")
        lines = scorecard.due_lines(self.conn, "S1", *YEAR, problems)
        return review.actions(card, lines, problems, drop)

    def test_good_supplier_has_nothing_to_raise(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1")
        self.assertEqual(self.raised(), [])

    def test_every_weak_metric_with_its_evidence(self):
        add_contract(self.conn, "C1", price=1000)
        add_po(self.conn, "L1", price=1100)                       # 10% above contract
        add_receipt(self.conn, "L1", quantity=80, rejected=8, received="2025-02-10")
        add_po(self.conn, "L2", price=1100)                       # never arrived
        topics = {a.topic: a for a in self.raised(drop=12.0)}
        self.assertEqual(set(topics), {"Late deliveries", "Short deliveries", "Rejected units",
                                       "Prices above contract", "Falling score"})
        self.assertEqual(topics["Late deliveries"].evidence,
                         "2 of 2 lines came after the promised date or not at all")
        self.assertEqual(topics["Short deliveries"].evidence, "120 ordered units never arrived")
        self.assertEqual(topics["Rejected units"].cents, 8 * 1100)
        self.assertEqual(topics["Prices above contract"].cents, 2 * 100 * 100)

    def test_money_first_then_the_rest(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", received="2025-02-10")
        add_invoice(self.conn, "L1", price=1200)
        first, second = self.raised()
        self.assertEqual((first.topic, first.cents), ("Wrong invoices", 20000))
        self.assertEqual(second.topic, "Late deliveries")
        self.assertEqual(review.summary(first),
                         "Wrong invoices: three-way match problems on 1 invoice for 1 line "
                         "($200.00). Ask for credit notes or corrected invoices before they are "
                         "paid.")


if __name__ == "__main__":
    unittest.main()
