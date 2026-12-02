import csv
import io
import unittest

from procurement import db, matching
from tests.web import SampleTestCase


class InvoicePageTests(SampleTestCase):
    def setUp(self):
        super().setUp()
        conn = db.connect(self.db)
        self.addCleanup(conn.close)
        self.problems = matching.match_all(conn)

    def exported(self, query=""):
        response = self.client.get("/invoices/problems.csv" + query)
        return list(csv.DictReader(io.StringIO(response.text)))

    def test_export_holds_every_problem(self):
        rows = self.exported()
        self.assertEqual(len(rows), len(self.problems))
        self.assertAlmostEqual(sum(float(row["at_risk_usd"]) for row in rows),
                               sum(p.cents for p in self.problems) / 100, places=2)

    def test_one_kind_can_be_chosen(self):
        for kind in matching.KINDS:
            rows = self.exported(f"?kind={kind}")
            self.assertEqual(len(rows), sum(p.kind == kind for p in self.problems))
            self.page(f"/invoices/?kind={kind}")

    def test_wider_tolerance_lets_more_pass(self):
        count = len(self.exported("?kind=PRICE"))
        fewer = len(self.exported("?kind=PRICE&price_share=4%25&price_limit=1000000"))
        self.assertTrue(0 < fewer < count)
        self.assertEqual(self.exported("?kind=PRICE&price_share=100%25&price_limit=1000000"), [])

    def test_dollar_limit_holds_small_shares_of_big_bills(self):
        # With the share switched off, only the dollar limit can hold a bill.
        held = self.exported("?kind=PRICE&price_share=100%25&price_limit=0")
        self.assertGreaterEqual(len(held), len(self.exported("?kind=PRICE")))
        for row in self.exported("?kind=PRICE&price_share=100%25&price_limit=20"):
            self.assertGreater(float(row["at_risk_usd"]), 20)
        self.assertIn("$100.00 on one", self.page(
            f"/invoices/{self.problems[0].po_line_id}"))

    def test_line_page_explains_its_problem(self):
        for kind in ("PRICE", "QUANTITY", "DUPLICATE", "NO_RECEIPT"):
            problem = next(p for p in self.problems if p.kind == kind)
            text = self.page(f"/invoices/{problem.po_line_id}")
            self.assertIn('<ul class="error">', text)
            self.assertIn(problem.invoice_id, text)

    def test_line_without_problem(self):
        bad = {p.po_line_id for p in self.problems}
        fine = next(f"L{n:06d}" for n in range(1, 1200) if f"L{n:06d}" not in bad)
        self.assertNotIn('class="error"', self.page(f"/invoices/{fine}"))

    def test_line_page_shows_what_a_credit_note_did(self):
        conn = db.connect(self.db)
        self.addCleanup(conn.close)
        line = conn.execute("SELECT po_line_id FROM invoices WHERE quantity < 0").fetchone()[0]
        text = self.page(f"/invoices/{line}")
        self.assertTrue("cancels a bill" in text or "credit note, gives back units" in text)

    def test_saved_tolerances_become_the_defaults(self):
        before = len(self.exported("?kind=PRICE"))
        response = self.client.post("/invoices/settings", data={
            "price_share": "1", "price_limit": "1000000", "qty_share": "0",
            "back": "/invoices/?kind=PRICE"})
        self.assertEqual(response.location, "/invoices/?kind=PRICE")
        self.assertEqual(len(self.exported("?kind=PRICE")), 0)
        self.assertEqual(len(self.exported("?kind=PRICE&price_share=0.01&price_limit=100")),
                         before)
        self.assertIn('name="price_share" value="1.0"', self.page("/invoices/"))

    def test_wrong_setting_is_not_saved_and_back_stays_on_this_site(self):
        self.assertEqual(self.client.post("/invoices/settings",
                                          data={"price_share": "7"}).status_code, 400)
        self.assertEqual(self.page("/invoices/").count('name="price_share" value="0.01"'), 2)
        response = self.client.post("/invoices/settings", data={"back": "//evil.example/"})
        self.assertEqual(response.location, "/invoices/")

    def test_wrong_input(self):
        self.page("/invoices/?kind=ODD", status=400)
        self.page("/invoices/?price_share=2", status=400)
        self.page("/invoices/?price_limit=-5", status=400)
        self.page("/invoices/L999999", status=404)


if __name__ == "__main__":
    unittest.main()
