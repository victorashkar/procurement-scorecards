import random
import unittest

from procurement import lot_sizing as lots
from tests.helpers import add_po, empty_db

# Worked by hand: order cost $100, holding $1 per unit per month.
DEMAND = [50, 60, 70, 10]


class LotSizingTests(unittest.TestCase):
    def plans(self, demand=DEMAND, order_cost=100, holding_cost=1):
        return {plan.method: plan for plan in lots.compare(demand, order_cost, holding_cost)}

    def test_every_method_by_hand(self):
        found = self.plans()
        self.assertEqual((found["Lot for lot"].orders, found["Lot for lot"].total),
                         ([50, 60, 70, 10], 400))
        # EOQ of the average: square root of 2 x 47.5 x 100 / 1 = 97.5, so 97.
        # Stock at month ends 47, 84, 14, 4: holding 149, two orders 200.
        self.assertEqual((found["Fixed EOQ"].orders, found["Fixed EOQ"].total),
                         ([97, 97, 0, 0], 349))
        # Months 1-2 then 3-4: holding 60 + 10, two orders.
        for method in ("Silver-Meal", "Wagner-Whitin"):
            self.assertEqual((found[method].orders, found[method].total),
                             ([110, 0, 80, 0], 270))

    def test_wagner_whitin_is_never_beaten(self):
        rng = random.Random(5)
        for _ in range(200):
            demand = [rng.choice([0, 0, 10, 40, 80, 200]) for _ in range(rng.randint(1, 12))]
            order_cost, holding_cost = rng.choice([10, 100, 500]), rng.choice([0.1, 1, 3])
            plans = self.plans(demand, order_cost, holding_cost)
            best = plans["Wagner-Whitin"].total
            for plan in plans.values():
                self.assertGreaterEqual(plan.total + 1e-9, best)
                stock = [sum(plan.orders[:t + 1]) - sum(demand[:t + 1])
                         for t in range(len(demand))]
                self.assertTrue(all(level >= 0 for level in stock), plan.method)

    def test_expensive_orders_mean_one_order(self):
        found = self.plans(order_cost=10_000)
        self.assertEqual(found["Wagner-Whitin"].orders, [190, 0, 0, 0])

    def test_free_stock_and_months_without_demand(self):
        found = self.plans([0, 30, 0, 20], holding_cost=0)
        self.assertEqual(found["Fixed EOQ"].orders, [50, 0, 0, 0])
        self.assertEqual(found["Wagner-Whitin"].total, 100)
        self.assertEqual(found["Lot for lot"].ordering, 200)

    def test_history_by_month_with_empty_months(self):
        self.assertEqual(lots.months_before("2025-02-14", 3), ["2024-12", "2025-01", "2025-02"])
        conn = empty_db()
        self.addCleanup(conn.close)
        add_po(conn, "L1", quantity=30, ordered="2024-12-03")
        add_po(conn, "L2", quantity=20, ordered="2024-12-30")
        add_po(conn, "L3", quantity=40, ordered="2025-02-01")
        add_po(conn, "L4", quantity=99, ordered="2025-03-01")  # after the window
        add_po(conn, "L5", item="I2", quantity=99, ordered="2025-01-01")
        self.assertEqual(lots.history(conn, "I1", "2025-02-14", 3),
                         [("2024-12", 50), ("2025-01", 0), ("2025-02", 40)])

    def test_running_short_is_refused(self):
        with self.assertRaisesRegex(ValueError, "runs out"):
            lots.cost("bad", [10, 0], [5, 6], 1, 1)


if __name__ == "__main__":
    unittest.main()
