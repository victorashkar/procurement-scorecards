import csv
import io
import re
import unittest

from tests.web import SampleTestCase


class SupplierPageTests(SampleTestCase):
    def exported(self, query=""):
        response = self.client.get("/suppliers/suppliers.csv" + query)
        return list(csv.DictReader(io.StringIO(response.text)))

    def test_list_shows_every_scored_supplier(self):
        text = self.page("/suppliers/")
        rows = self.exported()
        self.assertGreater(len(rows), 20)
        for row in rows:
            self.assertIn(f"/suppliers/{row['supplier_id']}?", text)

    def test_weights_change_the_score(self):
        only_fill = ("?weight_on_time=0&weight_quality=0&weight_price=0&weight_billing=0"
                     "&weight_fill=1")
        for row in self.exported(only_fill):
            if not row["fill"]:  # a supplier of services has no fill and no score
                self.assertEqual(row["score"], "")
                continue
            expected = 100 * min(1, max(0, (float(row["fill"]) - 0.90) / 0.10))
            self.assertAlmostEqual(float(row["score"]), expected, places=0)

    def test_detail_parts_add_up_to_the_score(self):
        rated = next(row for row in self.exported() if row["grade"] != "NR" and row["on_time"])
        text = self.page(f"/suppliers/{rated['supplier_id']}")
        self.assertIn(f"Score <strong>{rated['score']}</strong>", text)
        earned = re.findall(r'<td class="number">[\d.]+%</td>\s*<td class="number">([\d.]+)</td>\s*</tr>',
                            text)
        self.assertGreaterEqual(len(earned), 4)
        self.assertAlmostEqual(sum(map(float, earned)), float(rated["score"]), delta=0.3)
        self.assertEqual(text.count('href="/invoices/L'), int(rated["lines"]))

    def test_delivery_page_and_export(self):
        text = self.page("/suppliers/delivery")
        response = self.client.get("/suppliers/delivery.csv")
        rows = list(csv.DictReader(io.StringIO(response.text)))
        self.assertGreater(len(rows), 20)
        for row in rows:
            self.assertIn(f"/suppliers/{row['supplier_id']}?", text)
            self.assertLessEqual(float(row["otif"]),
                                 min(float(row["on_time_lines"]), float(row["in_full"])))
        on_time = {row["supplier_id"]: row["on_time"] for row in self.exported()}
        for row in rows:
            self.assertAlmostEqual(float(row["on_time_lines"]), float(on_time[row["supplier_id"]]),
                                   places=5)
        self.assertIn("No goods were due",
                      self.page("/suppliers/delivery?start=1990-01-01&end=1990-12-31"))

    def test_detail_lists_points_to_raise(self):
        worst = min((row for row in self.exported() if row["score"]), key=lambda r: float(r["score"]))
        text = self.page(f"/suppliers/{worst['supplier_id']}")
        self.assertIn("To raise at the next review", text)
        self.assertIn("<td>Ask ", text)

    def test_detail_shows_the_four_delivery_measures(self):
        rated = next(row for row in self.exported() if row["on_time"])
        self.assertIn("OTIF", self.page(f"/suppliers/{rated['supplier_id']}"))

    def test_saved_weights_become_the_defaults(self):
        only_fill = {"weight_on_time": "0", "weight_quality": "0", "weight_price": "0",
                     "weight_billing": "0", "weight_fill": "1", "min_lines": "10"}
        self.client.post("/suppliers/settings", data=only_fill)
        self.assertEqual(self.exported(), self.exported(
            "?" + "&".join(f"{name}={value}" for name, value in only_fill.items())))
        self.assertEqual(self.client.post("/suppliers/settings", data={
            **only_fill, "weight_fill": "0"}).status_code, 400)

    def test_supplier_below_the_minimum_is_not_rated(self):
        supplier_id = self.exported()[0]["supplier_id"]
        self.assertIn("1000 lines are needed",
                      self.page(f"/suppliers/{supplier_id}?min_lines=1000"))

    def test_trend_is_drawn_when_the_period_holds_a_quarter(self):
        supplier_id = next(r for r in self.exported() if int(r["lines"]) > 60)["supplier_id"]
        self.assertIn("<circle", self.page(f"/suppliers/{supplier_id}"))
        short = self.page(f"/suppliers/{supplier_id}?start=2024-05-02&end=2025-06-29")
        self.assertIn("2024 Q3", short)
        self.assertNotIn("2024 Q2", short)

    def test_methods_rank_the_same_suppliers(self):
        text = self.page("/suppliers/methods")
        rated = [row for row in self.exported() if row["grade"] != "NR"]
        self.assertIn("Rank agreement", text)
        for row in rated:
            self.assertIn(f"/suppliers/{row['supplier_id']}?", text)

    def test_free_mistakes_give_everyone_an_index_of_one(self):
        text = self.page("/suppliers/methods?late_line=0&bad_invoice=0&reject_share=0")
        self.assertEqual(set(re.findall(r"<td class=\"number spi\">([\d.]+)</td>", text)), {"1.0000"})

    def test_method_comparison_can_be_downloaded(self):
        rows = list(csv.DictReader(io.StringIO(
            self.client.get("/suppliers/methods.csv?late_line=0&bad_invoice=0").text)))
        self.assertGreater(len(rows), 5)
        self.assertEqual(sorted(int(row["spi_rank"]) for row in rows), list(range(1, len(rows) + 1)))
        for row in rows:
            costs = float(row["late_usd"]) + float(row["invoices_usd"]) + float(row["rejects_usd"])
            self.assertEqual((float(row["late_usd"]), float(row["invoices_usd"])), (0, 0))
            self.assertAlmostEqual(float(row["spi"]),
                                   (float(row["purchases_usd"]) + costs) / float(row["purchases_usd"]),
                                   places=4)

    def test_lines_of_one_supplier_can_be_downloaded(self):
        rated = next(row for row in self.exported() if row["on_time"])
        response = self.client.get(f"/suppliers/{rated['supplier_id']}/lines.csv")
        rows = list(csv.DictReader(io.StringIO(response.text)))
        self.assertEqual(len(rows), int(rated["lines"]))
        self.assertEqual(self.client.get("/suppliers/S999/lines.csv").status_code, 404)

    def test_methods_without_rated_suppliers(self):
        self.assertIn("No supplier has a grade", self.page("/suppliers/methods?min_lines=1000"))

    def test_wrong_costs_are_explained(self):
        for text in ("cheap", "nan", "-1"):
            self.page(f"/suppliers/methods?late_line={text}", status=400)

    def test_wrong_weights_are_explained(self):
        self.assertIn("Weight of Fill must be a whole number",
                      self.page("/suppliers/?weight_fill=x", status=400))
        zero = "&".join(f"weight_{m}=0" for m in ("on_time", "quality", "fill", "price", "billing"))
        self.assertIn("At least one weight", self.page("/suppliers/?" + zero, status=400))

    def test_unknown_supplier(self):
        self.page("/suppliers/S999", status=404)

    def test_empty_period(self):
        self.assertIn("No order was due", self.page("/suppliers/?start=2030-01-01&end=2030-02-01"))


if __name__ == "__main__":
    unittest.main()
