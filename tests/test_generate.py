import tempfile
import unittest
from collections import Counter

from procurement import db, loader
from procurement.generate import Generator, write_csvs


class GeneratorTests(unittest.TestCase):
    def test_same_seed_gives_same_data(self):
        self.assertEqual(Generator(200, seed=3).build(), Generator(200, seed=3).build())
        self.assertNotEqual(Generator(200, seed=3).build(), Generator(200, seed=4).build())

    def test_every_generated_row_loads(self):
        tables = Generator(500).build()
        with tempfile.TemporaryDirectory() as folder:
            write_csvs(tables, folder)
            conn = db.create()
            self.addCleanup(conn.close)
            counts, rejected = loader.load_folder(conn, folder)
        self.assertEqual(rejected, [])
        self.assertEqual(set(counts), set(loader.TABLES))
        for table, count in counts.items():
            self.assertEqual(count, len(tables[table]), table)

    def test_every_kind_of_error_is_planted(self):
        planted = Counter(r["kind"] for r in Generator(2000).build()["true_exceptions"])
        self.assertEqual(set(planted), {"PRICE", "QUANTITY", "DUPLICATE", "NO_RECEIPT"})

    def test_too_many_suppliers_is_refused(self):
        with self.assertRaises(ValueError):
            Generator(10, suppliers=1000).build()


if __name__ == "__main__":
    unittest.main()
