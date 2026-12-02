import random
import unittest

from procurement import ppv, spend_change
from tests.helpers import add_contract, add_po, empty_db

CURRENT = ("2025-01-01", "2025-12-31")


class PriceVarianceTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        self.count = 0

    def buy(self, day, quantity, price, supplier="S1", item="I1"):
        self.count += 1
        add_po(self.conn, f"L{self.count}", supplier, item, quantity, price, day)

    def variances(self, standard):
        return ppv.by_item(self.conn, standard, *CURRENT)

    def test_against_contract_by_hand(self):
        add_contract(self.conn, "C1", price=1000)
        self.buy("2025-03-01", 100, 1050)           # +$50
        self.buy("2025-04-01", 50, 980, "S2")       # -$10, cheaper elsewhere
        (row,) = self.variances("contract")
        self.assertEqual((row.units, row.spend_cents, row.standard_cents, row.ppv_cents),
                         (150, 154000, 150000, 4000))

    def test_cheapest_live_contract_is_the_standard(self):
        add_contract(self.conn, "C1", price=1000)
        add_contract(self.conn, "C2", supplier="S2", price=950)
        add_contract(self.conn, "C3", supplier="S2", price=500, start="2024-01-01",
                     end="2024-12-31")  # expired
        self.buy("2025-03-01", 10, 1000)
        (row,) = self.variances("contract")
        self.assertEqual(row.ppv_cents, 10 * 50)

    def test_lines_outside_every_contract_have_no_standard(self):
        add_contract(self.conn, "C1", price=1000, start="2025-06-01")
        self.buy("2025-03-01", 10, 1200)
        self.assertEqual(self.variances("contract"), [])
        self.assertEqual(ppv.uncovered_spend(self.conn, *CURRENT, []), 12000)

    def test_against_last_year_uses_the_weighted_average(self):
        self.buy("2024-02-01", 100, 1000)
        self.buy("2024-03-01", 300, 1200)  # average (100k + 360k) / 400 = $11.50
        self.buy("2025-02-01", 200, 1200)
        (row,) = self.variances("last_year")
        self.assertEqual((row.standard_cents, row.ppv_cents), (230000, 10000))

    def test_item_new_this_year_is_left_out(self):
        self.buy("2025-02-01", 200, 1200)
        self.assertEqual(self.variances("last_year"), [])

    def test_last_year_variance_is_price_plus_mix(self):
        rng = random.Random(3)
        for year in (2024, 2025):
            for _ in range(30):
                self.buy(f"{year}-{rng.randint(1, 12):02d}-10", rng.randint(1, 500),
                         rng.randint(500, 1500), rng.choice(["S1", "S2"]),
                         rng.choice(["I1", "I2"]))
        changes = {c.item_id: c for c in spend_change.by_item(
            self.conn, spend_change.same_days_year_before(*CURRENT), CURRENT)}
        for row in self.variances("last_year"):
            change = changes[row.item_id]
            self.assertAlmostEqual(row.ppv_cents, change.price + change.mix, delta=0.5)

    def test_total_and_order(self):
        add_contract(self.conn, "C1", price=1000)
        add_contract(self.conn, "C2", item="I2", price=100)
        self.buy("2025-03-01", 10, 900)
        self.buy("2025-03-01", 10, 150, item="I2")
        rows = self.variances("contract")
        self.assertEqual([r.item_id for r in rows], ["I2", "I1"])
        self.assertEqual(ppv.total(rows).ppv_cents, 500 - 1000)

    def test_unknown_standard(self):
        with self.assertRaises(ValueError):
            self.variances("budget")


if __name__ == "__main__":
    unittest.main()
