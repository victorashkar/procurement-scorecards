import csv
import io
import re
import unittest

from procurement import db, quotes, scorecard
from tests.web import SampleTestCase


class QuotePageTests(SampleTestCase):
    def setUp(self):
        super().setUp()
        conn = db.connect(self.db)
        self.addCleanup(conn.close)
        self.conn = conn

    def exported(self, rfq_id, query=""):
        response = self.client.get(f"/quotes/{rfq_id}.csv{query}")
        return list(csv.DictReader(io.StringIO(response.text)))

    def test_every_request_has_a_page_with_its_winner(self):
        cards = scorecard.build(self.conn, *db.period(self.conn))
        listed = self.page("/quotes/")
        for (rfq_id,) in self.conn.execute("SELECT rfq_id FROM rfqs").fetchall():
            self.assertIn(f"/quotes/{rfq_id}", listed)
            text = self.page(f"/quotes/{rfq_id}")
            best = quotes.recommend(quotes.compare(self.conn, rfq_id, cards))
            if best:
                self.assertIn(f"<td>Lowest landed cost</td><td>{best.name}</td>", text)
            else:
                self.assertIn("none is recommended", text)

    def test_discount_terms_follow_the_capital_rate(self):
        rfq_id = self.conn.execute("SELECT rfq_id FROM quotes WHERE discount_rate != '0'"
                                   ).fetchone()[0]
        self.assertIn("2/10 net", self.page(f"/quotes/{rfq_id}"))
        self.assertIn(": pay early", self.page(f"/quotes/{rfq_id}?capital_rate=0.08"))
        self.assertNotIn(": pay early", self.page(f"/quotes/{rfq_id}?capital_rate=0.9"))

    def test_ddp_quote_pays_no_duty_and_odd_freight_is_pointed_out(self):
        quote_id, rfq_id = self.conn.execute(
            "SELECT quote_id, rfq_id FROM quotes WHERE incoterm = 'DDP'").fetchone()
        row = next(r for r in self.exported(rfq_id) if r["quote_id"] == quote_id)
        self.assertEqual(float(row["duty_usd"]), 0)
        self.assertNotIn("Check these quotes", self.page(f"/quotes/{rfq_id}"))
        self.conn.execute("UPDATE quotes SET incoterm = 'CIF' WHERE rfq_id = ?", (rfq_id,))
        self.conn.commit()
        self.assertIn("CIF includes the main carriage", self.page(f"/quotes/{rfq_id}"))

    def test_one_supplier_or_two(self):
        text = self.page("/quotes/RFQ001")
        self.assertIn("One supplier or two", text)
        self.assertIn("With a second source taking at least 20.0%", text)
        self.assertIn("at least 40.0%", self.page("/quotes/RFQ001?second_share=40%25"))
        self.page("/quotes/RFQ001?second_share=0.9", status=400)

    def test_capacity_forces_a_split(self):
        rfq_id = "RFQ001"
        self.conn.execute("UPDATE quotes SET capacity = 1 + (SELECT annual_qty FROM rfqs "
                          "WHERE rfq_id = ?) / 2 WHERE rfq_id = ?", (rfq_id, rfq_id))
        self.conn.commit()
        text = self.page(f"/quotes/{rfq_id}")
        self.assertIn("split because no single supplier can deliver it all", text)
        self.assertIn("none is recommended", text)

    def test_order_plan_for_uneven_demand(self):
        text = self.page("/quotes/RFQ001/lots")
        self.assertIn("Wagner-Whitin", text)
        demand = "0,0,500,0,0,0,0,0,0,0,0,500"
        text = self.page(f"/quotes/RFQ001/lots?demand={demand}")
        self.assertIn("0, 0, 500, 0", text)
        totals = [float(t.replace(",", "")) for t in
                  re.findall(r"<td class=\"number\"><strong>\$([\d,]+)</strong>", text)]
        self.assertEqual(len(totals), 4)
        self.assertEqual(totals, sorted(totals))
        self.assertIn("nothing needs ordering", self.page("/quotes/RFQ001/lots?demand=" + "0," * 11 + "0"))
        for bad in ("1,2,3", "a,b", "-1" + ",1" * 11):
            self.page(f"/quotes/RFQ001/lots?demand={bad}", status=400)

    def test_order_plan_without_a_winner(self):
        self.conn.execute("UPDATE quotes SET capacity = 1 WHERE rfq_id = 'RFQ001'")
        self.conn.commit()
        self.assertIn("cannot deliver the whole year alone", self.page("/quotes/RFQ001/lots"))

    def test_saved_assumptions_apply_to_every_request(self):
        self.client.post("/quotes/settings", data={"order_cost": "0", "carrying_rate": "0",
                                                   "capital_rate": "0", "reject_cost_share": "0"})
        for rfq_id in ("RFQ001", "RFQ002"):
            for row in self.exported(rfq_id):
                self.assertEqual(float(row["ordering_usd"]), 0)
        self.assertEqual(self.client.post("/quotes/settings",
                                          data={"second_share": "0.9"}).status_code, 400)

    def test_exported_parts_add_up(self):
        rows = self.exported("RFQ001")
        self.assertGreater(len(rows), 1)
        for row in rows:
            parts = sum(float(row[f"{part}_usd"]) for part in quotes.PART_NAMES)
            self.assertAlmostEqual(parts, float(row["total_usd"]), delta=0.05)

    def test_assumptions_change_the_cost(self):
        free = "?order_cost=0&carrying_rate=0&capital_rate=0&reject_cost_share=0"
        for row in self.exported("RFQ001", free):
            self.assertEqual({row[f"{part}_usd"] for part in
                              ("ordering", "holding", "rejects")} - {"0.0", "-0.0"}, set())
            # Money costs nothing, so only an early-payment discount (2% here) is worth anything.
            self.assertIn(round(float(row["terms_usd"]) / float(row["goods_usd"]), 4), (0, -0.02))

    def test_percent_input_is_read(self):
        self.assertEqual(self.exported("RFQ001", "?carrying_rate=30%25"),
                         self.exported("RFQ001", "?carrying_rate=0.3"))

    def test_wrong_input_is_explained(self):
        self.assertIn("Annual quantity must be between",
                      self.page("/quotes/RFQ001?annual_qty=0", status=400))
        self.assertIn("Weight of price must be between 0 and 1",
                      self.page("/quotes/RFQ001?price_weight=60", status=400))

    def test_unknown_request(self):
        self.page("/quotes/RFQ999", status=404)
        self.page("/quotes/RFQ999.csv", status=404)

    def test_data_without_quotes(self):
        for table in ("price_breaks", "quotes"):
            self.conn.execute(f"DELETE FROM {table}")
        self.conn.commit()
        self.assertIn("No quote with a price", self.page("/quotes/RFQ001"))
        self.conn.execute("DELETE FROM rfqs")
        self.conn.commit()
        self.assertIn("has no requests", self.page("/quotes/"))


if __name__ == "__main__":
    unittest.main()
