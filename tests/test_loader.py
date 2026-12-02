import tempfile
import unittest
from pathlib import Path

from procurement import db, loader
from tests.helpers import empty_db

PO_HEADER = ("po_line_id,po_number,order_date,supplier_name,item_id,"
             "quantity,unit_price,promised_date\n")


class LoaderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def write(self, name, text):
        (self.folder / name).write_text(text, encoding="utf-8")

    def test_good_row_is_converted(self):
        self.write("po_lines.csv", PO_HEADER
                   + 'L1,PO1,1/5/2025,ACME,I1,"1,000","$2.50",2025-02-01\n')
        counts, rejected = loader.load_folder(self.conn, self.folder)
        self.assertEqual((counts, rejected), ({"po_lines": 1}, []))
        row = self.conn.execute("SELECT * FROM po_lines").fetchone()
        self.assertEqual((row["order_date"], row["quantity"], row["unit_price_cents"]),
                         ("2025-01-05", 1000, 250))
        self.assertIsNone(row["supplier_id"])

    def test_bad_rows_are_listed_and_good_rows_kept(self):
        self.write("po_lines.csv", PO_HEADER
                   + "L1,PO1,2025-01-05,ACME,I1,10,2.50,2025-02-01\n"
                   + "L2,PO1,2025-01-05,ACME,I1,-4,2.50,2025-02-01\n"
                   + "L3,PO1,2025-01-05,ACME,NOPE,10,2.50,2025-02-01\n"
                   + "L1,PO1,2025-01-05,ACME,I1,10,2.50,2025-02-01\n"
                   + "L5,PO1\n")
        counts, rejected = loader.load_folder(self.conn, self.folder)
        self.assertEqual(counts["po_lines"], 1)
        self.assertEqual([bad.line for bad in rejected], [3, 4, 5, 6])
        reasons = [bad.reason for bad in rejected]
        self.assertIn("quantity", reasons[0])
        self.assertEqual(reasons[1], "item_id: 'NOPE' is not in items.csv")
        self.assertEqual(reasons[2], "po_line_id: already used by an earlier row")
        self.assertIn("order_date", reasons[3])

    def test_optional_column_may_be_left_out_or_blank(self):
        self.write("items.csv", "item_id,description,category\nI7,Paint,Chemicals\n")
        loader.load_folder(self.conn, self.folder)
        self.write("items.csv", "item_id,description,category,receipt_required\n"
                   "I8,Cleaning,Services,no\nI9,Glue,Chemicals,\nI10,Tape,Packaging,maybe\n")
        _, rejected = loader.load_folder(self.conn, self.folder)
        self.assertEqual(dict(self.conn.execute(
            "SELECT item_id, receipt_required FROM items WHERE item_id IN ('I7', 'I8', 'I9')")),
            {"I7": 1, "I8": 0, "I9": 1})
        self.assertEqual([(bad.line, bad.reason) for bad in rejected],
                         [(4, "receipt_required: not yes or no: 'maybe'")])

    def test_incoterm_is_checked_and_written_in_capitals(self):
        self.assertEqual(loader.parse_incoterm(" ddp "), "DDP")
        with self.assertRaisesRegex(ValueError, "not an Incoterms 2020 rule"):
            loader.parse_incoterm("FOB Shanghai")

    def test_cannot_reject_more_than_was_received(self):
        self.write("po_lines.csv", PO_HEADER
                   + "L1,PO1,2025-01-05,ACME,I1,10,2.50,2025-02-01\n")
        self.write("receipts.csv", "receipt_id,po_line_id,receipt_date,quantity,rejected\n"
                                   "R1,L1,2025-01-20,10,11\n")
        _, rejected = loader.load_folder(self.conn, self.folder)
        self.assertEqual([(bad.file, bad.reason) for bad in rejected],
                         [("receipts.csv", "rejected: more units rejected than received")])

    def test_excel_byte_order_mark_is_ignored(self):
        self.write("items.csv", "﻿item_id,description,category\nI9,Nut,Fasteners\n")
        counts, _ = loader.load_folder(self.conn, self.folder)
        self.assertEqual(counts, {"items": 1})

    def test_missing_column_names_the_column(self):
        self.write("items.csv", "item_id,description\nI9,Nut\n")
        with self.assertRaisesRegex(ValueError, "category"):
            loader.load_folder(self.conn, self.folder)

    def test_file_that_is_not_utf8_text_is_named(self):
        (self.folder / "items.csv").write_bytes(b"item_id,description,category\nI9,Caf\xe9,X\n")
        with self.assertRaisesRegex(ValueError, "items.csv is not a UTF-8 CSV file"):
            loader.load_folder(self.conn, self.folder)

    def test_number_too_large_for_the_database_is_rejected(self):
        self.write("po_lines.csv", PO_HEADER
                   + "L1,PO1,2025-01-05,ACME,I1,99999999999999999999,2.50,2025-02-01\n"
                   + "L2,PO1,2025-01-05,ACME,I1,1,9e30,2025-02-01\n")
        _, rejected = loader.load_folder(self.conn, self.folder)
        self.assertIn("too large", rejected[0].reason)
        self.assertIn("too large", rejected[1].reason)

    def test_empty_folder_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            loader.load_folder(self.conn, self.folder)

    def test_create_does_not_overwrite(self):
        path = self.folder / "x.db"
        db.create(path).close()
        with self.assertRaises(FileExistsError):
            db.create(path)


if __name__ == "__main__":
    unittest.main()
