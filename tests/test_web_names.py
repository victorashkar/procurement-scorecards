import unittest

from procurement import db, names
from tests.web import SampleTestCase


class NamePageTests(SampleTestCase):
    def setUp(self):
        super().setUp()
        self.conn = db.connect(self.db)
        self.addCleanup(self.conn.close)
        self.typed = names.review_queue(self.conn)[0].typed

    def post(self, action, **form):
        return self.client.post(f"/names/{action}", data=form, follow_redirects=True)

    def linked(self):
        return self.conn.execute("SELECT DISTINCT supplier_id FROM po_lines "
                                 "WHERE supplier_name = ?", (self.typed,)).fetchone()[0]

    def test_queue_is_shown(self):
        self.assertIn(self.typed, self.page("/names/"))

    def test_decide_and_undo(self):
        before = len(names.review_queue(self.conn))
        self.assertIn('<button>Undo</button>',
                      self.post("decide", typed=self.typed, supplier_id="S001").text)
        self.assertEqual((self.linked(), len(names.review_queue(self.conn))), ("S001", before - 1))
        self.post("undo", typed=self.typed)
        self.assertEqual((self.linked(), len(names.review_queue(self.conn))), (None, before))

    def test_not_in_our_list(self):
        self.assertIn("<td>not in our list</td>",
                      self.post("decide", typed=self.typed, supplier_id="none").text)
        self.assertIsNone(self.linked())

    def test_wrong_input_changes_nothing(self):
        for form in ({"typed": self.typed}, {"typed": self.typed, "supplier_id": "S999"},
                     {"typed": "nobody", "supplier_id": "S001"}):
            self.assertEqual(self.post("decide", **form).status_code, 400)
        self.assertEqual(self.post("undo", typed="nobody").status_code, 400)
        self.assertIsNone(self.linked())

    def test_everything_decided(self):
        for item in names.review_queue(self.conn):
            names.decide(self.conn, item.typed, None)
        self.assertIn("Every name is linked or decided", self.page("/names/"))


if __name__ == "__main__":
    unittest.main()
