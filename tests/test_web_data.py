import io
import unittest

from tests.web import SampleTestCase, WebTestCase

SUPPLIERS = b"supplier_id,name,country,payment_days\nS1,Acme Steel Inc,US,30\n"
ITEMS = b"item_id,description,category\nI1,Steel bar,Metals\n"
PO_LINES = (b"po_line_id,po_number,order_date,supplier_name,item_id,quantity,unit_price,"
            b"promised_date\nL1,PO1,2025-01-05,ACME STEEL,I1,10,2.50,2025-02-01\n")


class EmptyTests(WebTestCase):
    def upload(self, **files):
        parts = [(io.BytesIO(content), name + ".csv") for name, content in files.items()]
        return self.client.post("/data/upload", data={"files": parts})

    def test_asks_for_data_first(self):
        self.assertIn("No data is loaded yet", self.page("/data"))
        self.assertEqual(self.client.get("/").location, "/data")

    def test_sample_is_loaded_and_called_synthetic(self):
        response = self.client.post("/data/sample", data={"lines": "80", "suppliers": "16",
                                                          "seed": "2"}, follow_redirects=True)
        self.assertIn("synthetic data made by procurement/generate.py (80 PO lines", response.text)

    def test_wrong_sample_size_is_explained_and_loads_nothing(self):
        for lines, message in (("many", "must be a whole number"),
                               ("9", "must be between 50 and 50,000")):
            response = self.client.post("/data/sample", data={"lines": lines})
            self.assertEqual(response.status_code, 400)
            self.assertIn(message, response.text)
        self.assertFalse(self.db.exists())

    def test_uploaded_files_are_loaded(self):
        response = self.upload(suppliers=SUPPLIERS, items=ITEMS, po_lines=PO_LINES)
        self.assertEqual(response.status_code, 302)
        self.assertIn("uploaded CSV files: items.csv, po_lines.csv, suppliers.csv",
                      self.page("/data"))

    def test_refused_rows_are_listed(self):
        self.upload(suppliers=SUPPLIERS, items=ITEMS,
                    po_lines=PO_LINES + b"L2,PO1,2025-13-05,ACME,I1,10,2.50,2025-02-01\n")
        self.assertIn("order_date: not a date", self.page("/data"))

    def test_rows_that_contradict_themselves_are_listed_to_check(self):
        self.upload(suppliers=SUPPLIERS, items=ITEMS,
                    po_lines=PO_LINES + b"L2,PO2,2025-03-05,ACME,I1,10,2.50,2025-02-01\n"
                                        b"L3,PO3,2025-03-05,ACME,I1,10,250.00,2025-04-01\n")
        text = self.page("/data")
        self.assertIn("<td>promised before ordered</td><td>L2</td>", text)
        self.assertIn("<td>price far from the usual</td><td>L3</td>", text)
        rows = self.client.get("/data/checks.csv").text.splitlines()
        self.assertEqual(rows[0], "rule,record,detail")
        self.assertEqual(len(rows), 3)

    def test_no_usable_order_line_leads_back_to_the_reasons(self):
        self.upload(suppliers=SUPPLIERS, items=ITEMS, po_lines=PO_LINES.replace(b"I1", b"I7"))
        response = self.client.get("/", follow_redirects=True)
        self.assertIn("no usable PO line", response.text)
        self.assertIn("I7", response.text)

    def test_database_of_another_version_asks_for_a_new_load(self):
        self.db.write_text("not a database")
        self.assertIn("No data is loaded yet", self.page("/data"))
        self.client.post("/data/sample", data={"lines": "60", "suppliers": "8"})
        self.assertIn("60 PO lines", self.page("/data"))

    def test_nothing_chosen(self):
        self.assertIn("Choose the CSV files", self.client.post("/data/upload").text)

    def test_unknown_file_name(self):
        response = self.upload(**{"../../evil": b"x"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Unknown file name", response.text)

    def test_missing_required_file(self):
        response = self.upload(items=ITEMS)
        self.assertIn("suppliers.csv, po_lines.csv", response.text)

    def test_file_with_wrong_columns(self):
        response = self.upload(suppliers=b"a,b\n1,2\n", items=ITEMS, po_lines=PO_LINES)
        self.assertEqual(response.status_code, 400)
        self.assertIn("suppliers.csv lacks column(s): supplier_id", response.text)
        self.assertFalse(self.db.exists())


class LoadedTests(SampleTestCase):
    def test_failed_upload_keeps_the_loaded_data(self):
        self.client.post("/data/upload", data={"files": (io.BytesIO(b"x"), "items.csv")})
        self.assertIn("1200 PO lines", self.page("/data"))

    def test_post_from_another_site_is_refused(self):
        response = self.client.post("/data/sample", headers={"Origin": "http://evil.example"})
        self.assertEqual(response.status_code, 403)
        self.assertIn("1200 PO lines", self.page("/data"))

    def test_unknown_page(self):
        self.assertIn("no such page", self.page("/nowhere", status=404))


if __name__ == "__main__":
    unittest.main()
