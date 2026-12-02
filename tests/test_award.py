import unittest

from procurement import award
from procurement.landed_cost import Cost
from procurement.quotes import Offer


def offer(quote_id, list_price, landed, blocked=""):
    cost = Cost(100, landed, 0, 0, 0, 0, 0, 0, landed, landed / 1000)
    return Offer(quote_id, "S" + quote_id, "Name " + quote_id, "B", list_price, cost, blocked)


OFFERS = [offer("2", 10.0, 10000), offer("3", 11.0, 10500), offer("1", 9.0, 12500)]
SCORES = {"S1": 95.0, "S2": 60.0, "S3": 90.0}


class AwardTests(unittest.TestCase):
    def choices(self, **settings):
        return [a.offer.quote_id for a in award.compare(OFFERS, SCORES, **settings)]

    def test_each_method_can_choose_another_supplier(self):
        self.assertEqual(self.choices(), ["1", "2", "3"])

    def test_value_by_hand(self):
        values = {v.offer.quote_id: v for v in award.best_value(OFFERS, SCORES, 0.6)}
        self.assertAlmostEqual(values["1"].price_points, 80)
        self.assertAlmostEqual(values["1"].total, 0.6 * 80 + 0.4 * 95)
        self.assertAlmostEqual(values["2"].total, 0.6 * 100 + 0.4 * 60)
        self.assertAlmostEqual(values["3"].total, 0.6 * 100 / 1.05 + 0.4 * 90)

    def test_price_only_and_score_only(self):
        self.assertEqual(self.choices(price_weight=1.0)[2], "2")
        self.assertEqual(self.choices(price_weight=0.0)[2], "1")

    def test_unrated_supplier_gets_the_neutral_score(self):
        (value,) = award.best_value([OFFERS[0]], {})
        self.assertEqual(value.supplier_score, award.UNRATED_SCORE)

    def test_blocked_supplier_is_never_chosen_and_sets_no_price(self):
        offers = OFFERS + [offer("4", 1.0, 100, blocked="graded D")]
        self.assertEqual([a.offer.quote_id for a in award.compare(offers, SCORES)],
                         self.choices())
        self.assertEqual(award.best_value(offers, SCORES), award.best_value(OFFERS, SCORES))

    def test_everyone_blocked(self):
        self.assertEqual(award.compare([offer("4", 1.0, 100, blocked="graded D")], {}), [])


if __name__ == "__main__":
    unittest.main()
