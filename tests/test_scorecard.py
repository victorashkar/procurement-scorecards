import unittest

from procurement import matching, scorecard
from tests.helpers import add_contract, add_invoice, add_po, add_receipt, empty_db

YEAR = ("2025-01-01", "2025-12-31")


class MeasureTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def metrics(self, period=YEAR):
        return scorecard.measure(self.conn, *period)["S1"]

    def test_on_time_uses_the_last_delivery(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", quantity=50, received="2025-01-20")
        add_receipt(self.conn, "L1", quantity=50, received="2025-02-05")
        add_po(self.conn, "L2")
        add_receipt(self.conn, "L2", received="2025-01-31")  # on the day is on time
        self.assertEqual(self.metrics()["on_time"], 0.5)

    def test_never_delivered_is_late_and_unfilled(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1")
        add_po(self.conn, "L2")
        metrics = self.metrics()
        self.assertEqual((metrics["on_time"], metrics["fill"]), (0.5, 0.5))

    def test_delivery_after_the_period_is_still_overdue_inside_it(self):
        add_po(self.conn, "L1", promised="2025-12-20")
        add_receipt(self.conn, "L1", received="2026-01-05")
        metrics = self.metrics()
        self.assertEqual((metrics["on_time"], metrics["fill"]), (0.0, 0.0))

    def test_extra_units_do_not_raise_fill_above_one(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", quantity=300)
        self.assertEqual(self.metrics()["fill"], 1.0)

    def test_nothing_delivered_is_late_with_quality_unknown(self):
        add_po(self.conn, "L1")
        metrics = self.metrics()
        self.assertEqual(metrics["on_time"], 0.0)
        self.assertIsNone(metrics["quality"])

    def test_services_count_as_lines_but_not_for_delivery(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", rejected=4)
        add_po(self.conn, "L2", item="I3")  # a service: no receipt, not late
        metrics = self.metrics()
        self.assertEqual((metrics["lines"], metrics["on_time"], metrics["fill"]), (2, 1.0, 1.0))
        self.assertAlmostEqual(metrics["quality"], 0.96)

    def test_supplier_of_services_only_has_no_delivery_metrics(self):
        add_po(self.conn, "L1", item="I3")
        metrics = self.metrics()
        self.assertEqual((metrics["on_time"], metrics["fill"], metrics["quality"]),
                         (None, None, None))

    def test_quality_is_by_units(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1", quantity=100, rejected=10)
        add_po(self.conn, "L2", quantity=300)
        add_receipt(self.conn, "L2", quantity=300)
        self.assertAlmostEqual(self.metrics()["quality"], 0.975)

    def test_orders_due_after_the_period_are_ignored(self):
        add_po(self.conn, "L1")
        add_receipt(self.conn, "L1")
        add_po(self.conn, "L2", promised="2026-03-01")
        self.assertEqual(self.metrics()["lines"], 1)

    def test_price_compares_only_lines_with_a_live_contract(self):
        add_contract(self.conn, "C1", price=1000, end="2025-06-30")
        add_po(self.conn, "L1", price=1050)
        add_po(self.conn, "L2", price=9999, ordered="2025-07-15", promised="2025-08-01")
        self.assertAlmostEqual(self.metrics()["price"], 0.05)

    def test_two_live_contracts_compare_each_line_once_with_the_cheaper(self):
        add_contract(self.conn, "C1", price=1000)
        add_contract(self.conn, "C2", price=800, start="2025-03-01")
        add_po(self.conn, "L1", price=1000, ordered="2025-01-05")
        add_po(self.conn, "L2", price=1000, ordered="2025-04-01", promised="2025-04-20")
        # Paid 200,000 for what the contracts price at 100,000 + 80,000.
        self.assertAlmostEqual(self.metrics()["price"], 200 / 180 - 1)

    def test_contract_at_no_charge_gives_no_price_metric(self):
        add_contract(self.conn, "C1", price=0)
        add_po(self.conn, "L1")
        self.assertIsNone(self.metrics()["price"])

    def test_no_contract_gives_no_price_metric(self):
        add_po(self.conn, "L1")
        self.assertIsNone(self.metrics()["price"])

    def test_billing_counts_lines_with_problems(self):
        for line, price in (("L1", 1000), ("L2", 1500)):
            add_po(self.conn, line)
            add_receipt(self.conn, line)
            add_invoice(self.conn, line, price=price)
        self.assertEqual(self.metrics()["billing"], 0.5)

    def test_unlinked_po_lines_belong_to_nobody(self):
        add_po(self.conn, "L1", supplier=None)
        self.assertEqual(scorecard.measure(self.conn, *YEAR), {})


class ScoreTests(unittest.TestCase):
    def test_points_are_a_straight_line_with_limits(self):
        self.assertAlmostEqual(scorecard.points_for(0.89, 0.80, 0.98), 50)
        self.assertEqual(scorecard.points_for(0.10, 0.80, 0.98), 0)
        self.assertEqual(scorecard.points_for(1.00, 0.80, 0.98), 100)

    def test_lower_is_better_works_too(self):
        self.assertAlmostEqual(scorecard.points_for(0.01, 0.05, 0.0), 80)
        self.assertEqual(scorecard.points_for(-0.02, 0.05, 0.0), 100)

    def test_weights_add_up_to_100(self):
        self.assertEqual(sum(rule[0] for rule in scorecard.RULES.values()), 100)

    def test_missing_metric_is_left_out(self):
        metrics = {"on_time": 0.98, "quality": 0.95, "fill": None, "price": None, "billing": None}
        overall, points = scorecard.score(metrics)
        self.assertAlmostEqual(overall, 100 * 30 / 55)
        self.assertEqual(set(points), {"on_time", "quality"})

    def test_nothing_measured(self):
        self.assertEqual(scorecard.score(dict.fromkeys(scorecard.RULES)), (None, {}))

    def test_grade_limits(self):
        grades = [scorecard.grade_for(s, 50) for s in (100, 85, 84.9, 70, 55, 54.9, 0)]
        self.assertEqual(grades, ["A", "A", "B", "B", "C", "D", "D"])
        self.assertEqual(scorecard.grade_for(69.96, 50), "B")
        self.assertEqual(scorecard.grade_for(100, 9), "NR")
        self.assertEqual(scorecard.grade_for(None, 99), "NR")


class ExplainTests(unittest.TestCase):
    def test_earned_points_add_up_to_the_score(self):
        metrics = {"lines": 50, "on_time": 0.89, "quality": 0.999, "fill": 0.95,
                   "price": None, "billing": 0.85}
        overall, points = scorecard.score(metrics)
        card = scorecard.Scorecard("S1", "Acme", 50, overall, "C", metrics, points)
        parts = {part.metric: part for part in scorecard.explain(card)}
        # Weights 30 + 25 + 15 + 15 = 85 are left once price is missing.
        self.assertAlmostEqual(parts["on_time"].earned, 30 / 85 * 50)
        self.assertAlmostEqual(parts["quality"].earned, 25 / 85 * 100)
        self.assertAlmostEqual(parts["fill"].earned, 15 / 85 * 50)
        self.assertAlmostEqual(parts["billing"].earned, 0)
        self.assertIsNone(parts["price"].earned)
        self.assertAlmostEqual(sum(p.earned for p in parts.values() if p.earned is not None),
                               overall)

    def test_other_weights_keep_the_limits(self):
        rules = scorecard.with_weights({**dict.fromkeys(scorecard.RULES, 0), "fill": 7})
        self.assertEqual(rules["fill"], (7, 0.90, 1.00))
        self.assertEqual(scorecard.score({"on_time": 0.0, "quality": 0.0, "fill": 1.0,
                                          "price": 1.0, "billing": 0.0}, rules)[0], 100)


class DueLineTests(unittest.TestCase):
    def test_facts_of_one_line(self):
        conn = empty_db()
        self.addCleanup(conn.close)
        add_contract(conn, "C1", price=900)
        add_po(conn, "L1", price=1000)
        add_receipt(conn, "L1", quantity=60, rejected=5, received="2025-01-20")
        add_receipt(conn, "L1", quantity=40, received="2025-02-03")
        add_invoice(conn, "L1", quantity=100)
        add_po(conn, "L2", promised="2026-01-31")
        (line,) = scorecard.due_lines(conn, "S1", *YEAR, matching.match_all(conn))
        self.assertEqual(line, ("L1", "Steel bar", 1, "2025-01-31", "2025-02-03", 100, 100, 5,
                                1000, 900, ["QUANTITY"]))


class BuildTests(unittest.TestCase):
    def test_not_rated_suppliers_come_last(self):
        conn = empty_db()
        self.addCleanup(conn.close)
        add_po(conn, "X1", supplier="S2")
        add_receipt(conn, "X1")
        for number in range(10):
            add_po(conn, f"L{number}")
            add_receipt(conn, f"L{number}", received="2025-03-01")
        cards = scorecard.build(conn, *YEAR)
        self.assertEqual([(c.name, c.grade) for c in cards],
                         [("Acme Steel Inc", "C"), ("Bolt Works LLC", "NR")])


if __name__ == "__main__":
    unittest.main()
