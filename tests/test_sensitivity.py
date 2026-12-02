import unittest

from procurement import landed_cost, sensitivity
from tests.test_landed_cost import quote

FREE = landed_cost.Assumptions(order_cost=0.0, carrying_rate=0.0, capital_rate=0.0,
                               reject_cost_share=0.0)


def candidate(quote_id, price, reject_rate=0.0, **changes):
    return sensitivity.Candidate(quote(quote_id=quote_id, breaks=[(1, price)], **changes),
                                 reject_rate)


class TargetCutTests(unittest.TestCase):
    def test_goods_only(self):
        # 1,000 x $10 must come down to $9,200: an 8% cut.
        cut = sensitivity.target_cut(candidate("Q1", 10.0), 1000, 9200, FREE)
        self.assertAlmostEqual(cut, 0.08, places=6)

    def test_freight_cannot_be_negotiated_away(self):
        # $10,000 goods + $1,000 freight to $9,200: goods may cost $8,200.
        cut = sensitivity.target_cut(candidate("Q1", 10.0, freight_unit=1.0), 1000, 9200, FREE)
        self.assertAlmostEqual(cut, 0.18, places=6)

    def test_cut_reaches_the_target_with_all_costs(self):
        loser = candidate("Q1", 12.0, 0.03, freight_order=80.0, duty_rate=0.05, lead_days=40,
                          payment_days=30)
        cut = sensitivity.target_cut(loser, 2500, 27000)
        self.assertTrue(0 < cut < 1)
        self.assertAlmostEqual(
            sensitivity.total(loser, 2500, landed_cost.DEFAULTS, 1 - cut), 27000, places=2)

    def test_already_there_or_out_of_reach(self):
        self.assertEqual(sensitivity.target_cut(candidate("Q1", 10.0), 1000, 10000, FREE), 0.0)
        dear = candidate("Q1", 10.0, freight_unit=12.0)
        self.assertIsNone(sensitivity.target_cut(dear, 1000, 10000, FREE))


class TippingTests(unittest.TestCase):
    def points(self, candidates, annual=1000, assume=FREE):
        return {p.name: p for p in sensitivity.tipping_points(candidates, annual, assume)}

    def test_reject_handling_decides(self):
        # Q1 $10 with 10% rejects, Q2 $10.30 without. Equal when 10 x 0.1 x share = 0.30.
        found = self.points([candidate("Q1", 10.0, 0.1), candidate("Q2", 10.3)],
                            assume=FREE._replace(reject_cost_share=0.2))["reject cost share"]
        self.assertEqual((found.change_below, found.winner_above), (None, "Q2"))
        self.assertTrue(0.3 <= found.change_above <= 0.3 * 1.05)

    def test_nothing_changes_the_winner(self):
        for point in self.points([candidate("Q1", 10.0), candidate("Q2", 11.0)]).values():
            self.assertEqual((point.winner_below, point.winner_above), (None, None))

    def test_volume_decides_between_setup_freight_and_price(self):
        # Minimum order 1,000 for the cheap quote; small needs favour the dear one.
        assume = FREE._replace(order_cost=10.0, carrying_rate=0.2)
        found = self.points([candidate("Q1", 10.0, min_qty=1000), candidate("Q2", 11.0)],
                            annual=2000, assume=assume)["annual quantity"]
        self.assertEqual(found.winner_below, "Q2")
        self.assertLess(found.change_below, 2000)

    def test_more_volume_than_the_cheap_supplier_can_deliver(self):
        found = self.points([candidate("Q1", 10.0, capacity=2400), candidate("Q2", 11.0)],
                            annual=2000)["annual quantity"]
        self.assertEqual(found.winner_above, "Q2")
        self.assertTrue(2400 < found.change_above <= 2400 * 1.05)


if __name__ == "__main__":
    unittest.main()
