import random
import unittest

from procurement import spend, spend_change
from tests.helpers import add_po, empty_db

BASE = ("2024-01-01", "2024-12-31")
CURRENT = ("2025-01-01", "2025-12-31")


class SpendChangeTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        self.count = 0

    def buy(self, year, quantity, price, supplier="S1", item="I1"):
        self.count += 1
        add_po(self.conn, f"L{self.count}", supplier, item, quantity, price, f"{year}-05-01")

    def changes(self):
        return spend_change.by_item(self.conn, BASE, CURRENT)

    def parts(self):
        (change,) = self.changes()
        return [round(part, 6) for part in (change.volume, change.price, change.mix)]

    def test_only_volume(self):
        self.buy(2024, 100, 1000)
        self.buy(2025, 130, 1000)
        self.assertEqual(self.parts(), [30000, 0, 0])

    def test_only_price_is_valued_on_the_new_quantity(self):
        self.buy(2024, 100, 1000)
        self.buy(2025, 100, 1100)
        self.assertEqual(self.parts(), [0, 10000, 0])

    def test_only_mix(self):
        # Same prices and quantity, but 50 units moved to the supplier at $12.
        self.buy(2024, 100, 1000, "S1")
        self.buy(2024, 100, 1200, "S2")
        self.buy(2025, 50, 1000, "S1")
        self.buy(2025, 150, 1200, "S2")
        self.assertEqual(self.parts(), [0, 0, 50 * 200])

    def test_all_three_by_hand(self):
        # 2024: 100 at $10 and 100 at $12, average $11. 2025: 200 at $10.50 (was $10)
        # and 100 at $12.
        self.buy(2024, 100, 1000, "S1")
        self.buy(2024, 100, 1200, "S2")
        self.buy(2025, 200, 1050, "S1")
        self.buy(2025, 100, 1200, "S2")
        # volume 100 x 11.00; price 200 x 0.50; mix 200 x (10 - 11) + 100 x (12 - 11)
        self.assertEqual(self.parts(), [110000, 10000, -10000])

    def test_supplier_new_for_the_item_is_mix(self):
        self.buy(2024, 100, 1000, "S1")
        self.buy(2025, 100, 900, "S2")
        self.assertEqual(self.parts(), [0, 0, -10000])

    def test_new_and_dropped_items(self):
        self.buy(2024, 10, 1000, item="I1")
        self.buy(2025, 20, 300, item="I2")
        dropped, new = self.changes()
        self.assertEqual((dropped.dropped, new.new), (-10000, 6000))

    def test_parts_add_up_on_random_purchases(self):
        rng = random.Random(4)
        for year in (2024, 2025):
            for _ in range(60):
                self.buy(year, rng.randint(1, 500), rng.randint(50, 3000),
                         rng.choice(["S1", "S2", None]), rng.choice(["I1", "I2"]))
        for change in self.changes():
            self.assertAlmostEqual(
                change.volume + change.price + change.mix + change.new + change.dropped,
                change.after - change.before, places=4)
        whole = spend_change.total(self.changes())
        self.assertEqual((whole.before, whole.after),
                         (spend.total(self.conn, *BASE), spend.total(self.conn, *CURRENT)))

    def test_nothing_bought(self):
        self.assertEqual(self.changes(), [])
        self.assertEqual(spend_change.total([]).after, 0)

    def test_leap_day_has_a_year_before(self):
        self.assertEqual(spend_change.same_days_year_before("2024-02-29", "2024-12-31"),
                         ("2023-02-28", "2023-12-31"))


if __name__ == "__main__":
    unittest.main()
