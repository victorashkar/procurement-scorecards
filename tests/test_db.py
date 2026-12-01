import sqlite3
import tempfile
import unittest
from pathlib import Path

from procurement import db
from tests.helpers import add_invoice, add_po, add_receipt, empty_db


class VersionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "x.db"

    def test_own_database_opens(self):
        db.create(self.path).close()
        db.connect(self.path).close()

    def test_other_version_and_other_file_are_refused(self):
        old = sqlite3.connect(self.path)
        old.execute("PRAGMA user_version = 1")
        old.close()
        with self.assertRaisesRegex(ValueError, "not made by this version"):
            db.connect(self.path)
        self.path.write_text("this is not a database at all, only some text")
        with self.assertRaisesRegex(ValueError, "not made by this version"):
            db.connect(self.path)


class PeriodTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def test_no_orders_have_no_period(self):
        self.assertIsNone(db.period(self.conn))

    def test_ends_with_the_last_event_of_any_kind(self):
        add_po(self.conn, "L1", ordered="2025-01-05")
        self.assertEqual(db.period(self.conn), ("2025-01-05", "2025-01-05"))
        add_receipt(self.conn, "L1", received="2025-01-30")
        self.assertEqual(db.period(self.conn), ("2025-01-05", "2025-01-30"))
        add_invoice(self.conn, "L1", dated="2025-02-04")
        self.assertEqual(db.period(self.conn), ("2025-01-05", "2025-02-04"))


if __name__ == "__main__":
    unittest.main()
