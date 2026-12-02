import tempfile
import unittest
from pathlib import Path

from procurement import db, generate, names, settings, workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "data"
        self.db = Path(folder.name) / "test.db"

    def opened(self):
        conn = db.connect(self.db)
        self.addCleanup(conn.close)
        return conn

    def build(self, lines=40):
        generate.write_sample(self.data, lines, 10, 3)
        return workspace.build(self.db, self.data)

    def test_keeps_the_source_and_the_rejected_rows(self):
        generate.write_sample(self.data, 40, 10, 3)
        with open(self.data / "items.csv", "a", encoding="utf-8") as handle:
            handle.write("I999,,Metals\n")
        workspace.build(self.db, self.data)
        conn = self.opened()
        self.assertIn("40 PO lines, 10 suppliers, seed 3", workspace.source(conn))
        (bad,) = workspace.rejected_rows(conn)
        self.assertEqual((bad.file, bad.line), ("items.csv", 47))

    def test_folder_without_a_note_is_named(self):
        self.build()
        (self.data / workspace.SOURCE_NOTE).unlink()
        workspace.build(self.db, self.data)
        self.assertEqual(workspace.source(self.opened()), "CSV files from data")

    def test_second_load_replaces_the_first(self):
        self.build(40)
        self.build(25)
        count = self.opened().execute("SELECT count(*) FROM po_lines").fetchone()[0]
        self.assertEqual(count, 25)

    def test_name_decisions_survive_a_new_load(self):
        self.build(40)
        conn = db.connect(self.db)
        typed = conn.execute("SELECT DISTINCT supplier_name FROM po_lines LIMIT 2").fetchall()
        names.decide(conn, typed[0][0], "S002")
        names.decide(conn, typed[1][0], None)
        conn.close()
        loaded = workspace.build(self.db, self.data)
        self.assertEqual(loaded.kept, 2)
        conn = self.opened()
        self.assertEqual(len(names.decisions(conn)), 2)
        self.assertEqual({row[0] for row in conn.execute(
            "SELECT DISTINCT supplier_id FROM po_lines WHERE supplier_name = ?", typed[0])},
            {"S002"})

    def test_saved_settings_survive_a_new_load(self):
        self.build(40)
        conn = db.connect(self.db)
        settings.save(conn, "quotes", {"order_cost": "90"})
        conn.close()
        self.build(25)
        self.assertEqual(settings.everything(self.opened()), [("order_cost", "90")])

    def test_decision_about_a_name_that_is_gone_is_dropped(self):
        self.build(40)
        conn = db.connect(self.db)
        conn.execute("INSERT INTO name_decisions VALUES ('Nobody Typed This', 'S001')")
        conn.commit()
        conn.close()
        self.assertEqual(self.build(25).kept, 0)

    def test_failed_load_keeps_the_old_database(self):
        self.build(40)
        (self.data / "items.csv").write_text("wrong,columns\n1,2\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "items.csv lacks column"):
            workspace.build(self.db, self.data)
        count = self.opened().execute("SELECT count(*) FROM po_lines").fetchone()[0]
        self.assertEqual(count, 40)
        self.assertEqual(list(self.db.parent.glob("*.part")), [])


if __name__ == "__main__":
    unittest.main()
