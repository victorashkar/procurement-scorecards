import unittest

from procurement import sensitivity, split
from tests.test_landed_cost import quote
from tests.test_sensitivity import FREE, candidate


def shape(plan):
    return [(part.quote_id, part.qty) for part in plan.parts]


class SplitTests(unittest.TestCase):
    def test_one_supplier_when_it_can_deliver_everything(self):
        plan = split.best([candidate("Q1", 10.0), candidate("Q2", 11.0)], 1000, FREE)
        self.assertEqual((shape(plan), plan.total), ([("Q1", 1000)], 10000))

    def test_capacity_forces_a_split_by_hand(self):
        # Q1 can deliver 600 at $10; the other 400 come from Q2 at $11.
        plan = split.best([candidate("Q1", 10.0, capacity=600), candidate("Q2", 11.0)],
                          1000, FREE)
        self.assertEqual((shape(plan), plan.total), ([("Q1", 600), ("Q2", 400)], 10400))

    def test_second_source_gets_at_least_the_minimum_share(self):
        plan = split.best([candidate("Q1", 10.0), candidate("Q2", 11.0)], 1000, FREE,
                          min_share=0.2)
        self.assertEqual((shape(plan), plan.total), ([("Q1", 800), ("Q2", 200)], 10200))

    def test_split_loses_the_price_break(self):
        # $9 from 600 units: one supplier at 1,000 beats 800 + 200, even from equal quotes.
        same = [sensitivity.Candidate(quote(quote_id=quote_id, breaks=[(1, 10.0), (600, 9.0)]), 0.0)
                for quote_id in ("Q1", "Q2")]
        alone = split.best(same, 1000, FREE)
        both = split.best(same, 1000, FREE, min_share=0.4)
        self.assertEqual(alone.total, 9000)
        # Best is 600 at $9 and 400 at $10; 500 + 500 would pay $10 for all.
        self.assertEqual(sorted(part.qty for part in both.parts), [400, 600])
        self.assertEqual(both.total, 5400 + 4000)

    def test_parts_always_add_up_to_the_need(self):
        candidates = [candidate("Q1", 10.0, capacity=300), candidate("Q2", 11.0, capacity=900),
                      candidate("Q3", 12.0)]
        for plan in split.plans(candidates, 1000, FREE):
            self.assertEqual(sum(part.qty for part in plan.parts), 1000)
            self.assertAlmostEqual(plan.total, sum(part.cost.total for part in plan.parts))

    def test_too_little_capacity_together(self):
        self.assertIsNone(split.best([candidate("Q1", 10.0, capacity=300),
                                      candidate("Q2", 11.0, capacity=300)], 1000, FREE))


if __name__ == "__main__":
    unittest.main()
