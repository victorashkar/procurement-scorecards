import random
import unittest

from procurement import landed_cost as lc


def quote(**changes):
    facts = dict(quote_id="Q1", supplier_id="S1", fx=1.0, min_qty=1, multiple=1,
                 freight_order=0.0, freight_unit=0.0, duty_rate=0.0, lead_days=0,
                 payment_days=0, breaks=[(1, 10.0)])
    facts.update(changes)
    return lc.Quote(**facts)


class CostTests(unittest.TestCase):
    def test_every_part_by_hand(self):
        # 1,000 a year in 10 orders of 100, at 8 EUR = 10 USD each.
        q = quote(fx=1.25, freight_order=40.0, freight_unit=0.4, duty_rate=0.05,
                  lead_days=73, payment_days=73, breaks=[(1, 8.0)])
        cost = lc.cost_at(q, 1000, 100, reject_rate=0.02)
        self.assertAlmostEqual(cost.goods, 10000)
        self.assertAlmostEqual(cost.freight, (10 * 40 + 1000 * 0.4) * 1.25)
        self.assertAlmostEqual(cost.duty, 500)
        self.assertAlmostEqual(cost.ordering, 750)
        self.assertAlmostEqual(cost.holding, (50 + 200) * 10.5 * 0.20)
        self.assertAlmostEqual(cost.rejects, 100)
        self.assertAlmostEqual(cost.terms, -160)
        self.assertAlmostEqual(cost.total, 10000 + 1000 + 500 + 750 + 525 + 100 - 160)
        self.assertAlmostEqual(cost.per_unit, cost.total / 1000)

    def test_price_breaks_start_at_their_quantity(self):
        q = quote(breaks=[(1, 10.0), (500, 9.0)])
        self.assertEqual([lc.price_at(q, n) for n in (1, 499, 500, 900)], [10, 10, 9, 9])

    def test_no_price_below_the_first_break(self):
        with self.assertRaises(ValueError):
            lc.price_at(quote(breaks=[(100, 9.0)]), 99)


class BestSizeTests(unittest.TestCase):
    def test_textbook_eoq(self):
        # sqrt(2 * 1200 * 75 / (10 * 0.2)) = 300
        self.assertEqual(lc.best_cost(quote(), 1200).order_qty, 300)

    def test_buys_more_to_reach_a_good_break(self):
        q = quote(breaks=[(1, 10.0), (500, 9.0)])
        self.assertEqual(lc.best_cost(q, 1200).order_qty, 500)

    def test_ignores_a_break_that_does_not_pay(self):
        q = quote(breaks=[(1, 10.0), (1000, 9.99)])
        self.assertEqual(lc.best_cost(q, 1200).order_qty, 300)

    def test_minimum_above_a_years_need_is_still_possible(self):
        self.assertEqual(lc.best_cost(quote(min_qty=500), 100).order_qty, 500)

    def test_never_more_than_a_year_of_stock(self):
        self.assertEqual(lc.best_cost(quote(breaks=[(1, 0.01)]), 100).order_qty, 100)

    def test_matches_brute_force_on_random_quotes(self):
        rng = random.Random(1)
        for _ in range(300):
            price = rng.uniform(0.5, 60)
            q = quote(
                fx=rng.choice([1.0, 0.14, 1.1]), min_qty=rng.choice([1, 30, 130]),
                multiple=rng.choice([1, 7, 25]), freight_order=rng.uniform(0, 600),
                duty_rate=rng.choice([0, 0.05]), lead_days=rng.randint(1, 60),
                breaks=[(1, price), (rng.randint(50, 200), price * 0.96),
                        (rng.randint(201, 400), price * 0.9)])
            annual = rng.randint(20, 900)
            low, high = lc.size_limits(q, annual)
            brute = min(lc.cost_at(q, annual, size).total
                        for size in range(low, high + 1, q.multiple))
            self.assertAlmostEqual(lc.best_cost(q, annual).total, brute, places=6)


if __name__ == "__main__":
    unittest.main()
