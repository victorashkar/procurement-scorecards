import unittest

from procurement import matching
from tests.helpers import add_invoice, add_po, add_receipt, empty_db


class ThreeWayMatchTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        add_po(self.conn, "L1", quantity=100, price=1000)

    def found(self, **limits):
        tolerances = matching.TOLERANCES._replace(**limits)
        return [(p.kind, p.cents) for p in matching.match_all(self.conn, tolerances)]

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
        self.assertEqual(self.found(price_share=0.02), [])

    def test_price_exactly_at_tolerance_passes(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", price=1010)
        self.assertEqual(self.found(), [])

    def test_small_share_of_a_big_bill_is_held_by_the_dollar_limit(self):
        # 0.5% is inside the share, but 10,000 units x $0.05 = $500 is above $100.
        add_po(self.conn, "L2", quantity=10_000)
        add_receipt(self.conn, "L2", quantity=10_000)
        add_invoice(self.conn, "L2", quantity=10_000, price=1005)
        self.assertEqual(self.found(), [("PRICE", 50000)])
        self.assertEqual(self.found(price_cents=50000), [])

    def test_large_share_of_a_small_bill_is_held_by_the_share(self):
        # 20% above the order, but only 100 x $2 = $200 at risk.
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", price=1200)
        self.assertEqual(self.found(price_cents=1_000_000), [("PRICE", 20000)])

    def test_price_below_po_is_not_a_problem(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", price=900)
        self.assertEqual(self.found(), [])

    def test_billed_for_rejected_units(self):
        add_receipt(self.conn, "L1", quantity=100, rejected=10)
        add_invoice(self.conn, "L1", quantity=100)
        self.assertEqual(self.found(), [("QUANTITY", 10000)])
        self.assertEqual(self.found(qty_share=0.2), [])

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

    def test_credit_note_cancels_a_wrong_bill(self):
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", price=1100, number="A1")
        add_invoice(self.conn, "L1", quantity=-100, price=1100, number="CN1",
                    dated="2025-02-05")
        add_invoice(self.conn, "L1", number="A2", dated="2025-02-06")
        self.assertEqual(self.found(), [])
        facts = matching.line_facts(self.conn, "L1")
        self.assertEqual([b["invoice_number"] for b in facts.bills.cancelled], ["A1", "CN1"])
        self.assertEqual(facts.bills.net, 100)
        self.assertEqual([matching.role(facts, invoice) for invoice in facts.invoices],
                         ["cancelled by a credit note", "cancels a bill", "counted"])

    def test_credit_note_for_some_units_lowers_what_is_billed(self):
        add_receipt(self.conn, "L1", quantity=100, rejected=10)
        add_invoice(self.conn, "L1", quantity=100)
        add_invoice(self.conn, "L1", quantity=-10, dated="2025-02-05")
        self.assertEqual(self.found(), [])

    def test_credit_note_that_is_too_small_leaves_the_rest_at_risk(self):
        add_receipt(self.conn, "L1", quantity=100, rejected=10)
        add_invoice(self.conn, "L1", quantity=100)
        add_invoice(self.conn, "L1", quantity=-4, dated="2025-02-05")
        self.assertEqual(self.found(), [("QUANTITY", 6000)])

    def test_rebill_after_a_partial_credit_is_not_a_duplicate(self):
        # 50 billed twice, 20 credited: 80 billed for 80 accepted.
        add_receipt(self.conn, "L1", quantity=80)
        add_invoice(self.conn, "L1", quantity=50, number="A1")
        add_invoice(self.conn, "L1", quantity=-20, number="CN1")
        add_invoice(self.conn, "L1", quantity=50, number="A2", dated="2025-02-08")
        self.assertEqual(self.found(), [])

    def test_repeat_of_a_bill_without_receipt_is_still_at_risk(self):
        add_invoice(self.conn, "L1", number="A1")
        add_invoice(self.conn, "L1", number="A-1", dated="2025-02-09")
        self.assertEqual(self.found(), [("NO_RECEIPT", 100000), ("NO_RECEIPT", 100000)])

    def test_service_is_matched_with_the_order_alone(self):
        add_po(self.conn, "L2", item="I3", quantity=40, price=5000)
        add_invoice(self.conn, "L2", quantity=40, price=5000)
        self.assertEqual(self.found(), [])

    def test_service_billed_beyond_the_order(self):
        add_po(self.conn, "L2", item="I3", quantity=40, price=5000)
        add_invoice(self.conn, "L2", quantity=44, price=5000, number="S1")
        self.assertEqual(self.found(), [("QUANTITY", 20000)])
        self.assertEqual(matching.explain(matching.line_facts(self.conn, "L2")), [
            "After repeats and credit notes 44 units are billed, but 40 were ordered "
            "(a service)."])

    def test_service_repeat_bill_is_a_duplicate(self):
        add_po(self.conn, "L2", item="I3", quantity=40, price=5000)
        add_invoice(self.conn, "L2", quantity=40, price=5000, number="S1")
        add_invoice(self.conn, "L2", quantity=40, price=5000, number="S2")
        self.assertEqual(self.found(), [("DUPLICATE", 200000)])

    def test_equal_bill_that_is_partly_owed_is_too_many_units_not_a_repeat(self):
        # Two shipments of 5, one unit rejected: 9 accepted, billed 5 + 5.
        add_po(self.conn, "L2", quantity=10)
        add_receipt(self.conn, "L2", quantity=5)
        add_receipt(self.conn, "L2", quantity=5, rejected=1)
        add_invoice(self.conn, "L2", quantity=5, number="A1")
        add_invoice(self.conn, "L2", quantity=5, number="A2", dated="2025-02-03")
        self.assertEqual(self.found(), [("QUANTITY", 1000)])

    def test_accepted_and_billed_above_the_order(self):
        add_receipt(self.conn, "L1", quantity=120)
        add_invoice(self.conn, "L1", quantity=120)
        self.assertEqual(self.found(), [("OVER_ORDER", 20000)])
        self.assertEqual(self.found(qty_share=0.2), [])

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

    def test_one_line_alone_gives_the_same_problems(self):
        add_receipt(self.conn, "L1", quantity=130, rejected=10)
        add_invoice(self.conn, "L1", quantity=150, price=1100)
        add_po(self.conn, "L2")
        add_invoice(self.conn, "L2")
        everything = matching.match_all(self.conn)
        for line in ("L1", "L2"):
            self.assertEqual(matching.line_facts(self.conn, line).problems,
                             [p for p in everything if p.po_line_id == line])
        self.assertIsNone(matching.line_facts(self.conn, "L9"))

    def explained(self):
        return matching.explain(matching.line_facts(self.conn, "L1"))

    def test_explanations_name_the_numbers(self):
        add_receipt(self.conn, "L1", quantity=130, rejected=10)
        add_invoice(self.conn, "L1", quantity=150, price=1100, number="A1")
        self.assertEqual(self.explained(), [
            "A1 bills $11.00 a unit; the order says $10.00.",
            "After repeats and credit notes 150 units are billed, but 120 were accepted.",
            "120 units are accepted and billed, but 100 were ordered."])

    def test_explanation_of_a_repeat_and_of_a_bill_without_delivery(self):
        add_invoice(self.conn, "L1", number="A1")
        self.assertEqual(self.explained(),
                         ["A1 bills 100 units, but no receipt was recorded."])
        add_receipt(self.conn, "L1")
        add_invoice(self.conn, "L1", number="A-1", dated="2025-02-09")
        self.assertEqual(self.explained(),
                         ["A-1 repeats an earlier bill for the same 100 units at $10.00."])


if __name__ == "__main__":
    unittest.main()
