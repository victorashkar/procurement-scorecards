import csv
import io
import unittest

from procurement import db, spend
from procurement.web.export import safe
from tests.web import SampleTestCase


class SpendPageTests(SampleTestCase):
    def rows(self, url):
        response = self.client.get(url)
        self.assertEqual(response.mimetype, "text/csv")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        return list(csv.DictReader(io.StringIO(response.text)))

    def test_every_grouping_has_a_page(self):
        for dimension in spend.GROUP_BY:
            text = self.page(f"/spend/?by={dimension}")
            self.assertIn(f"By {dimension}", text)
            self.assertIn("<svg", text)

    def test_export_adds_up_to_the_total(self):
        conn = db.connect(self.db)
        self.addCleanup(conn.close)
        total = spend.total(conn, *db.period(conn)) / 100
        for dimension in spend.GROUP_BY:
            rows = self.rows(f"/spend/spend.csv?by={dimension}")
            self.assertAlmostEqual(sum(float(row["spend_usd"]) for row in rows), total, places=2)
            self.assertAlmostEqual(sum(float(row["share"]) for row in rows), 1, places=4)

    def test_lines_behind_a_group(self):
        group = self.rows("/spend/spend.csv?by=category")[0]
        lines = self.rows(f"/spend/lines.csv?by=category&key={group['category']}")
        self.assertEqual(len(lines), int(group["lines"]))
        self.assertAlmostEqual(sum(float(line["spend_usd"]) for line in lines),
                               float(group["spend_usd"]), places=2)
        self.assertIn(lines[0]["po_line"],
                      self.page(f"/spend/lines?by=category&key={group['category']}"))

    def test_lines_without_a_supplier(self):
        self.assertIn("not linked", self.page("/spend/lines?by=supplier"))

    def test_change_compares_with_the_same_days_a_year_before(self):
        text = self.page("/spend/change?start=2025-02-01&end=2025-05-31")
        self.assertIn('name="base_start" value="2024-02-01"', text)
        rows = self.rows("/spend/change.csv?start=2025-02-01&end=2025-05-31")
        for row in rows:
            parts = sum(float(row[f"{part}_usd"])
                        for part in ("volume", "price", "mix", "new", "dropped"))
            self.assertAlmostEqual(parts, float(row["after_usd"]) - float(row["before_usd"]),
                                   delta=0.04)

    def test_change_without_dates_or_orders(self):
        self.page("/spend/change")
        self.assertIn("No orders in either period",
                      self.page("/spend/change?start=2031-01-01&end=2031-12-31"))

    def test_change_periods_may_not_overlap(self):
        self.assertIn("must end before", self.page(
            "/spend/change?start=2025-01-01&end=2025-12-31&base_start=2024-06-01"
            "&base_end=2025-06-01", status=400))
        self.assertIn("must end before", self.page(
            "/spend/change?start=2024-01-01&end=2025-12-31", status=400))

    def test_price_variance_page_and_export_agree(self):
        for standard in ("contract", "last_year"):
            query = f"?standard={standard}&start=2025-01-01&end=2025-12-31"
            text = self.page("/spend/ppv" + query)
            rows = self.rows("/spend/ppv.csv" + query)
            self.assertGreater(len(rows), 3)
            for row in rows:
                self.assertAlmostEqual(float(row["ppv_usd"]),
                                       float(row["spend_usd"]) - float(row["at_standard_usd"]),
                                       places=1)
            self.assertIn("Purchase price variance", text)

    def test_price_variance_without_a_standard(self):
        self.assertIn("has a last year",
                      self.page("/spend/ppv?standard=last_year&start=2024-01-01&end=2024-03-31"))
        self.page("/spend/ppv?standard=budget", status=400)

    def test_kraljic_page_and_export(self):
        text = self.page("/spend/kraljic")
        rows = self.rows("/spend/kraljic.csv")
        self.assertGreater(len(rows), 4)
        self.assertAlmostEqual(sum(float(row["share"]) for row in rows), 1.0, places=4)
        for row in rows:
            self.assertIn(row["category"], text)
            self.assertAlmostEqual(float(row["supply_risk"]),
                                   (int(row["hhi"]) / 10000 + float(row["import_share"])) / 2,
                                   places=5)
        self.assertEqual(text.count("<circle"), len(rows))
        self.assertIn("No linked orders",
                      self.page("/spend/kraljic?start=1990-01-01&end=1990-12-31"))

    def test_empty_period(self):
        text = self.page("/spend/?start=2030-01-01&end=2030-02-01")
        self.assertIn("No orders in this period", text)

    def test_unknown_grouping(self):
        self.assertIn("must be one of category", self.page("/spend/?by=colour", status=400))


class ExportTests(unittest.TestCase):
    def test_typed_text_cannot_become_a_formula(self):
        self.assertEqual(safe("=1+1"), "'=1+1")
        self.assertEqual(safe("@SUM(A1)"), "'@SUM(A1)")

    def test_numbers_and_plain_text_are_unchanged(self):
        self.assertEqual([safe(-5.5), safe("Acme-Co"), safe(None)], [-5.5, "Acme-Co", ""])


if __name__ == "__main__":
    unittest.main()
