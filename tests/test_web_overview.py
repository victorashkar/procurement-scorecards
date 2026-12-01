import unittest

from procurement import db, spend
from procurement.web.charts import whole_dollars
from tests.web import SampleTestCase


class OverviewTests(SampleTestCase):
    def test_totals_are_those_of_the_whole_data(self):
        conn = db.connect(self.db)
        self.addCleanup(conn.close)
        text = self.page("/")
        self.assertIn(f"<dd>{whole_dollars(spend.total(conn, *db.period(conn)))}</dd>", text)
        self.assertIn("synthetic data", text)
        self.assertEqual(text.count("<svg"), 2)

    def test_period_is_applied(self):
        conn = db.connect(self.db)
        self.addCleanup(conn.close)
        total = whole_dollars(spend.total(conn, "2024-03-01", "2024-03-31"))
        self.assertIn(total, self.page("/?start=2024-03-01&end=2024-03-31"))

    def test_period_without_orders(self):
        text = self.page("/?start=2030-01-01&end=2030-12-31")
        self.assertIn("<dd>$0</dd>", text)
        self.assertIn("Nothing to draw", text)

    def test_wrong_dates_are_explained(self):
        self.assertIn("must be a date", self.page("/?start=soon", status=400))
        self.assertIn("1900-01-01 or later", self.page("/?start=0001-01-01", status=400))
        self.assertIn("is after To", self.page("/?start=2025-02-01&end=2025-01-01", status=400))


if __name__ == "__main__":
    unittest.main()
