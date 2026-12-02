"""Every result in docs/WORKED_EXAMPLE.md, worked out by hand there."""

import unittest
from pathlib import Path

from procurement import (
    award,
    cost_ratio,
    db,
    delivery,
    kraljic,
    loader,
    matching,
    names,
    ppv,
    quotes,
    review,
    scorecard,
    spend,
)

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

    def test_points_to_raise_with_alpha(self):
        problems = matching.match_all(self.conn)
        card = next(c for c in scorecard.build(self.conn, *YEAR) if c.supplier_id == "S1")
        lines = scorecard.due_lines(self.conn, "S1", *YEAR, problems)
        raised = review.actions(card, lines, problems)
        self.assertEqual([(a.topic, a.cents) for a in raised],
                         [("Wrong invoices", 6020), ("Late deliveries", None)])
        self.assertEqual(raised[1].evidence,
                         "1 of 4 lines came after the promised date or not at all")

    def test_delivery_four_ways(self):
        alpha = next(row for row in delivery.by_supplier(self.conn, *YEAR)
                     if row.supplier_id == "S1")
        self.assertEqual((alpha.on_time_lines, alpha.on_time_units, alpha.in_full, alpha.otif),
                         (0.75, 0.725, 0.5, 0.25))

    def test_price_variance_and_kraljic(self):
        (row,) = ppv.by_item(self.conn, "contract", *YEAR)
        self.assertEqual((row.spend_cents, row.standard_cents, row.ppv_cents),
                         (512000, 500000, 12000))
        self.assertEqual(ppv.by_item(self.conn, "last_year", *YEAR), [])
        (metals,) = kraljic.positions(self.conn, *YEAR)
        self.assertAlmostEqual(metals.risk, 0.3313)
        self.assertEqual(metals.quadrant, "leverage")

    def test_credit_note(self):
        self.conn.execute("INSERT INTO invoices VALUES ('V7', 'CN-1', 'L2', '2025-03-05', -2, 1010)")
        self.assertEqual([(p.po_line_id, p.kind) for p in matching.match_all(self.conn)],
                         [("L3", "PRICE"), ("L5", "DUPLICATE")])

    def test_service(self):
        self.conn.execute("UPDATE items SET receipt_required = 0")
        self.assertNotIn("L4", {p.po_line_id for p in matching.match_all(self.conn)})
        self.assertIsNone(scorecard.measure(self.conn, *YEAR)["S1"]["on_time"])

    def test_early_payment_discount(self):
        self.conn.execute("UPDATE quotes SET discount_rate = '0.02', discount_days = 10, "
                          "payment_days = 30 WHERE quote_id = 'Q1'")
        offers = {o.quote_id: o for o in quotes.compare(self.conn, "RFQ1")}
        self.assertAlmostEqual(offers["Q1"].cost.terms, -265.78, places=2)
        self.assertAlmostEqual(offers["Q1"].cost.total, 12994.22, places=2)
        self.assertEqual(quotes.recommend(list(offers.values())).quote_id, "Q1")

    def test_ddp(self):
        self.conn.execute("UPDATE quotes SET incoterm = 'DDP' WHERE quote_id = 'Q2'")
        beta = next(o for o in quotes.compare(self.conn, "RFQ1") if o.quote_id == "Q2")
        self.assertEqual((beta.cost.order_qty, beta.cost.duty), (600, 0))
        self.assertAlmostEqual(beta.cost.holding, 972)
        self.assertAlmostEqual(beta.cost.total, 12553.2)


if __name__ == "__main__":
    unittest.main()
