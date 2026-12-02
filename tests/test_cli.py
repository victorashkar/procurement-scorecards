import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from procurement import report
from procurement.__main__ import main


def run(*argv):
    """Run the command line; returns (exit code, printed text, error text)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(arg) for arg in argv])
    return code, out.getvalue(), err.getvalue()


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "data"
        self.db = Path(folder.name) / "test.db"
        self.out = Path(folder.name) / "report.md"

    def prepare(self):
        self.assertEqual(run("generate", "--out", self.data, "--lines", 600)[0], 0)
        self.assertEqual(run("load", "--data", self.data, "--db", self.db)[0], 0)

    def test_from_csv_to_report(self):
        self.prepare()
        self.assertEqual(run("report", "--db", self.db, "--out", self.out)[0], 0)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("Data: synthetic data made by procurement/generate.py (600 PO lines", text)
        for heading in ("### By category", "### Off-contract spend", "## Supplier scorecards",
                        "## Three-way match problems", "## Supplier names to review"):
            self.assertIn(heading, text)

    def test_quotes_for_one_rfq(self):
        self.prepare()
        code, text, _ = run("quotes", "RFQ001", "--db", self.db)
        self.assertEqual(code, 0)
        self.assertEqual(text.count("## RFQ"), 1)
        self.assertIn("synthetic", text)
        self.assertIn("ecommended", text)

    def test_rejected_rows_are_printed(self):
        run("generate", "--out", self.data, "--lines", 50)
        with open(self.data / "items.csv", "a", encoding="utf-8") as handle:
            handle.write("I999,,Metals\n")
        _, text, _ = run("load", "--data", self.data, "--db", self.db)
        self.assertIn("REJECTED items.csv line 47: description", text)

    def test_rows_to_check_are_printed(self):
        run("generate", "--out", self.data, "--lines", 50)
        with open(self.data / "po_lines.csv", "a", encoding="utf-8") as handle:
            handle.write("L999999,PO9,2025-03-05,Someone,I001,10,1.00,2025-02-01\n")
        _, text, _ = run("load", "--data", self.data, "--db", self.db)
        self.assertIn("CHECK L999999 (promised before ordered)", text)

    def test_errors_are_short_and_set_the_exit_code(self):
        self.prepare()
        for argv in (("report", "--db", "missing.db"), ("quotes", "NOPE", "--db", self.db),
                     ("load", "--data", self.data, "--db", self.db)):
            with self.subTest(argv):
                code, _, error = run(*argv)
                self.assertEqual(code, 1)
                self.assertTrue(error.startswith("error: "))

    def test_failed_load_leaves_no_database(self):
        self.data.mkdir()
        self.assertEqual(run("load", "--data", self.data, "--db", self.db)[0], 1)
        self.assertFalse(self.db.exists())


class TableTests(unittest.TestCase):
    def test_pipes_are_escaped(self):
        self.assertIn("a\\|b", report.table(["x"], [("a|b",)]))


if __name__ == "__main__":
    unittest.main()
