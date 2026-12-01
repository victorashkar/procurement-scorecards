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
