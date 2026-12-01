"""Every result in docs/WORKED_EXAMPLE.md, worked out by hand there."""

import unittest
from pathlib import Path

from procurement import award, cost_ratio, db, loader, matching, names, quotes, scorecard, spend

FOLDER = Path(__file__).parent.parent / "docs" / "example"
YEAR = ("2025-01-01", "2025-12-31")


class WorkedExampleTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.create()
        self.addCleanup(self.conn.close)
        _, rejected = loader.load_folder(self.conn, FOLDER)
        self.assertEqual(rejected, [])
        names.link_po_lines(self.conn)

    def test_three_spellings_are_one_supplier(self):
        suppliers = self.conn.execute("SELECT supplier_id FROM po_lines ORDER BY po_line_id")
        self.assertEqual([row[0] for row in suppliers], ["S1", "S1", "S1", "S1", "S2"])

    def test_three_way_match(self):
        self.assertEqual([(p.po_line_id, p.kind, p.cents) for p in matching.match_all(self.conn)],
                         [("L2", "QUANTITY", 2020), ("L3", "PRICE", 4000),
                          ("L5", "DUPLICATE", 110000)])

    def test_scorecard(self):
        card = next(c for c in scorecard.build(self.conn, *YEAR) if c.supplier_id == "S1")
        earned = {part.metric: round(part.earned, 2) for part in scorecard.explain(card)}
        self.assertEqual(earned, {"on_time": 0, "quality": 22.89, "fill": 11.25, "price": 13.5,
                                  "billing": 0})
        self.assertAlmostEqual(card.score, 47.64, places=2)
        self.assertEqual(card.grade, "NR")
        self.assertEqual(scorecard.grade_for(card.score, 4, min_lines=4), "D")

    def test_cost_ratio(self):
        ratings = {r.supplier_id: r for r in cost_ratio.rate(self.conn, *YEAR)}
        self.assertAlmostEqual(ratings["S1"].spi, 4300.10 / 4020)
        self.assertAlmostEqual(ratings["S2"].spi, 1160 / 1100)

    def test_spend(self):
        self.assertEqual(spend.total(self.conn, *YEAR), 512000)
        self.assertEqual(spend.concentration(self.conn, *YEAR)[0].hhi, 6626)
        (leak,) = spend.off_contract(self.conn, *YEAR)
        self.assertEqual((leak.spend_cents, leak.extra_cents), (110000, 10000))

    def test_quotes(self):
        offers = quotes.compare(self.conn, "RFQ1", scorecard.build(self.conn, *YEAR))
        beta, alpha = offers
        for offer, size, parts in (
                (alpha, 300, (12000, 600, 0, 300, 300, 60, 0)),
                (beta, 600, (10800, 750, 540, 150, 1020.6, 54, -172.8))):
            self.assertEqual(offer.cost.order_qty, size)
            for name, dollars in zip(quotes.PART_NAMES, parts):
                self.assertAlmostEqual(getattr(offer.cost, name), dollars, msg=name)
        self.assertAlmostEqual(alpha.cost.total, 13260)
        self.assertAlmostEqual(beta.cost.total, 13141.8)
        self.assertEqual({a.offer.name for a in award.compare(offers, {})}, {"Beta Supply LLC"})


if __name__ == "__main__":
    unittest.main()
