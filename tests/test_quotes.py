import unittest

from procurement import landed_cost, quotes, scorecard
from tests.helpers import empty_db


def card(supplier_id, grade, quality=1.0):
    return scorecard.Scorecard(supplier_id, supplier_id, 50, 80.0, grade,
                               {"quality": quality}, {})


class QuoteTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        self.conn.execute("INSERT INTO fx_rates VALUES ('USD', '1'), ('EUR', '1.10')")
        self.conn.execute("INSERT INTO rfqs VALUES ('RFQ1', 'I1', 1000)")
        # S1 has the lower price but costly freight and duty.
        self.add("Q1", "S1", cents=900, freight=50000, duty="0.05")
        self.add("Q2", "S2", cents=1000, freight=5000, duty="0")

    def add(self, quote_id, supplier, cents, freight, duty, currency="USD", discount="0",
            discount_days=0, incoterm="FCA", capacity=0):
        self.conn.execute("INSERT INTO quotes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (quote_id, "RFQ1", supplier, currency, 1, 1, freight, 0, duty, 10, 30,
                           discount, discount_days, incoterm, capacity))
        self.conn.execute("INSERT INTO price_breaks VALUES (?, 1, ?)", (quote_id, cents))

    def test_lowest_price_is_not_the_lowest_landed_cost(self):
        offers = quotes.compare(self.conn, "RFQ1")
        self.assertEqual(quotes.lowest_list_price(offers).quote_id, "Q1")
        self.assertEqual(quotes.recommend(offers).quote_id, "Q2")

    def test_early_payment_discount_is_read_and_can_change_the_winner(self):
        # Q3 lists $10.10, 1% above Q2, but gives 2% for paying within 10 days.
        self.add("Q3", "S1", cents=1010, freight=5000, duty="0", discount="0.02",
                 discount_days=10)
        offers = {offer.quote_id: offer for offer in quotes.compare(self.conn, "RFQ1")}
        q3 = next(q for q in quotes.read_quotes(self.conn, "RFQ1") if q.quote_id == "Q3")
        self.assertEqual((q3.discount, q3.discount_days), (0.02, 10))
        self.assertAlmostEqual(offers["Q3"].cost.terms,
                               -offers["Q3"].cost.goods * (0.02 + 0.98 * 0.08 * 10 / 365))
        self.assertEqual(quotes.recommend(list(offers.values())).quote_id, "Q3")
        self.assertEqual(quotes.payment_terms(q3, 0.08),
                         "2/10 net 30: pay early, skipping costs 37.2% a year")
        self.assertEqual(quotes.payment_terms(q3, 0.50),
                         "2/10 net 30: pay at net, skipping costs 37.2% a year")

    def test_ddp_quote_is_read_without_duty(self):
        self.add("Q3", "S1", cents=945, freight=0, duty="0.05", incoterm="DDP")
        offers = {offer.quote_id: offer for offer in quotes.compare(self.conn, "RFQ1")}
        self.assertEqual(offers["Q3"].cost.duty, 0)
        self.assertGreater(offers["Q1"].cost.duty, 0)

    def test_gap_between_two_quotes_by_hand(self):
        q1, q2 = (landed_cost.cost_at(q, 1000, 100) for q in quotes.read_quotes(self.conn, "RFQ1"))
        gap = dict(quotes.cost_gap(q1, q2))
        self.assertAlmostEqual(gap["goods"], -1000)  # $1 a unit cheaper
        self.assertAlmostEqual(gap["freight"], 10 * (500 - 50))
        self.assertAlmostEqual(gap["duty"], 450)
        self.assertAlmostEqual(sum(gap.values()), q1.total - q2.total)
        self.assertEqual(quotes.cost_gap(q1, q2)[0][0], "freight")

    def test_another_volume_can_be_tried(self):
        small = quotes.compare(self.conn, "RFQ1", annual_qty=10)
        self.assertAlmostEqual(small[0].cost.goods, 100)

    def test_grade_d_supplier_is_shown_but_not_recommended(self):
        offers = quotes.compare(self.conn, "RFQ1", [card("S2", "D")])
        self.assertEqual([(o.quote_id, o.blocked) for o in offers],
                         [("Q1", ""), ("Q2", "graded D")])
        self.assertEqual(quotes.recommend(offers).quote_id, "Q1")

    def test_supplier_without_the_capacity_is_shown_but_not_recommended(self):
        self.conn.execute("UPDATE quotes SET capacity = 999 WHERE quote_id = 'Q2'")
        offers = quotes.compare(self.conn, "RFQ1")
        self.assertEqual(offers[-1].blocked, "can deliver 999 of 1,000 a year")
        self.assertEqual(quotes.recommend(offers).quote_id, "Q1")
        self.assertEqual(quotes.recommend(quotes.compare(self.conn, "RFQ1", annual_qty=999)
                                          ).quote_id, "Q2")

    def test_everyone_blocked_means_no_recommendation(self):
        offers = quotes.compare(self.conn, "RFQ1", [card("S1", "D"), card("S2", "D")])
        self.assertIsNone(quotes.recommend(offers))
        self.assertIsNone(quotes.lowest_list_price(offers))

    def test_measured_reject_rate_is_used(self):
        offers = quotes.compare(self.conn, "RFQ1", [card("S2", "B", quality=0.9)])
        offer = next(o for o in offers if o.quote_id == "Q2")
        self.assertAlmostEqual(offer.cost.rejects, offer.cost.goods * 0.1 * 0.5)

    def test_unrated_supplier_gets_the_default_reject_rate(self):
        self.assertEqual(quotes.reject_rate(card("S1", "NR")), quotes.DEFAULT_REJECT_RATE)
        self.assertEqual(quotes.reject_rate(None), quotes.DEFAULT_REJECT_RATE)

    def test_list_price_is_converted_to_dollars(self):
        self.add("Q3", "S1", cents=1000, freight=0, duty="0", currency="EUR")
        offer = next(o for o in quotes.compare(self.conn, "RFQ1") if o.quote_id == "Q3")
        self.assertAlmostEqual(offer.list_price, 11.0)

    def test_quote_without_prices_is_skipped(self):
        self.conn.execute("DELETE FROM price_breaks WHERE quote_id = 'Q2'")
        self.assertEqual(len(quotes.compare(self.conn, "RFQ1")), 1)

    def test_unknown_rfq(self):
        with self.assertRaisesRegex(ValueError, "RFQ9"):
            quotes.compare(self.conn, "RFQ9")


if __name__ == "__main__":
    unittest.main()
