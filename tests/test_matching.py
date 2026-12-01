import unittest

from procurement import matching
from tests.helpers import add_invoice, add_po, add_receipt, empty_db


class ThreeWayMatchTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        add_po(self.conn, "L1", quantity=100, price=1000)

    def found(self, **limits):
        return [(p.kind, p.cents) for p in matching.match_all(self.conn, **limits)]

    def test_everything_agrees(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1")
        self.assertEqual(self.found(), [])

    def test_order_not_billed_yet_is_fine(self):
        self.assertEqual(self.found(), [])

    def test_price_above_tolerance(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", price=1020)
        self.assertEqual(self.found(), [("PRICE", 2000)])
        self.assertEqual(self.found(price_tolerance=0.02), [])

    def test_price_exactly_at_tolerance_passes(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", price=1010)
        self.assertEqual(self.found(), [])

    def test_price_below_po_is_not_a_problem(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", price=900)
        self.assertEqual(self.found(), [])

    def test_billed_for_rejected_units(self):
        add_receipt(self.conn, "L1", quantity=100, rejected=10)
        add_invoice(self.conn, "L1", quantity=100)
        self.assertEqual(self.found(), [("QUANTITY", 10000)])
        self.assertEqual(self.found(qty_tolerance=0.2), [])

    def test_billed_with_nothing_received(self):
        add_invoice(self.conn, "L1")
        self.assertEqual(self.found(), [("NO_RECEIPT", 100000)])

    def test_same_number_in_another_format_is_a_duplicate(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", number="INV-0042")
        add_invoice(self.conn, "L1", number="inv 0042", dated="2025-02-09")
        self.assertEqual(self.found(), [("DUPLICATE", 100000)])

    def test_new_number_for_the_same_bill_is_a_duplicate(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", number="A1")
        add_invoice(self.conn, "L1", number="A2")
        self.assertEqual(self.found(), [("DUPLICATE", 100000)])

    def test_two_equal_shipments_are_not_a_duplicate(self):
        for number in ("A1", "A2"):
            add_receipt(self.conn, "L1", quantity=50)
            add_invoice(self.conn, "L1", quantity=50, number=number)
        self.assertEqual(self.found(), [])

    def test_third_equal_bill_for_two_shipments_is_a_duplicate(self):
        for number in ("A1", "A2"):
            add_receipt(self.conn, "L1", quantity=50)
            add_invoice(self.conn, "L1", quantity=50, number=number)
        add_invoice(self.conn, "L1", quantity=50, number="A3", dated="2025-02-20")
        self.assertEqual(self.found(), [("DUPLICATE", 50000)])

    def test_accepted_and_billed_above_the_order(self):
        add_receipt(self.conn, "L1", quantity=120)
        add_invoice(self.conn, "L1", quantity=120)
        self.assertEqual(self.found(), [("OVER_ORDER", 20000)])
        self.assertEqual(self.found(qty_tolerance=0.2), [])

    def test_over_delivery_billed_as_ordered_is_fine(self):
        add_receipt(self.conn, "L1", quantity=120)
        add_invoice(self.conn, "L1", quantity=100)
        self.assertEqual(self.found(), [])

    def test_a_unit_is_never_at_risk_twice(self):
        # 150 billed, 120 accepted, 100 ordered: 30 not accepted, 20 not ordered.
        add_receipt(self.conn, "L1", quantity=130, rejected=10)
        add_invoice(self.conn, "L1", quantity=150)
        self.assertEqual(self.found(), [("QUANTITY", 30000), ("OVER_ORDER", 20000)])

    def test_one_line_can_have_two_problems(self):
        add_receipt(self.conn, "L1", quantity=90)
        add_invoice(self.conn, "L1", quantity=100, price=1100)
        self.assertEqual(self.found(), [("PRICE", 10000), ("QUANTITY", 10000)])


if __name__ == "__main__":
    unittest.main()
