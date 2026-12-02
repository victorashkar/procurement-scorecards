import unittest

from procurement import checks
from tests.helpers import add_contract, add_invoice, add_po, add_receipt, empty_db


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def found(self):
        return [(f.rule, f.record) for f in checks.run(self.conn)]

    def test_clean_data_has_no_findings(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1")
        add_contract(self.conn, "C1")
        self.assertEqual(self.found(), [])

    def test_dates_out_of_order(self):
        add_po(self.conn, "L1", ordered="2025-03-01", promised="2025-02-01")
        add_receipt(self.conn, "L1", received="2025-02-15")
        add_invoice(self.conn, "L1", dated="2025-02-20")
        add_contract(self.conn, "C1", start="2025-06-01", end="2025-05-31")
        self.assertEqual(self.found(), [("promised before ordered", "L1"),
                                        ("received before ordered", "R1"),
                                        ("billed before ordered", "V1"),
                                        ("contract ends before it starts", "C1")])

    def test_price_far_from_the_median(self):
        for n, cents in enumerate([1000, 1100, 950, 5000, 199, 201, 5001], 1):
            add_po(self.conn, f"L{n}", price=cents)
        # Median $10.00: $50.00 and $2.00 are exactly 5 times off and pass.
        found = checks.run(self.conn)
        self.assertEqual([(f.record) for f in found], ["L5", "L7"])
        self.assertEqual(found[0].detail, "$1.99 a unit; the median for I1 is $10.00")

    def test_items_are_compared_with_themselves(self):
        add_po(self.conn, "L1", item="I1", price=10)
        add_po(self.conn, "L2", item="I2", price=100000)
        self.assertEqual(self.found(), [])


if __name__ == "__main__":
    unittest.main()
