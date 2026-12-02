import unittest

from procurement import settings
from tests.helpers import empty_db


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def test_saved_values_are_defaults_that_a_request_overrides(self):
        settings.save(self.conn, "invoices", {"price_share": "0.02", "qty_share": " 0.1 "})
        self.assertEqual(settings.load(self.conn, "invoices"),
                         {"price_share": "0.02", "qty_share": "0.1"})
        self.assertEqual(settings.merged(self.conn, "invoices", {"price_share": "0.05"}),
                         {"price_share": "0.05", "qty_share": "0.1"})

    def test_saving_again_forgets_what_is_left_blank(self):
        settings.save(self.conn, "invoices", {"price_share": "0.02", "qty_share": "0.1"})
        settings.save(self.conn, "invoices", {"price_share": "0.03", "qty_share": ""})
        self.assertEqual(settings.load(self.conn, "invoices"), {"price_share": "0.03"})

    def test_only_known_names_of_the_group_are_kept(self):
        settings.save(self.conn, "quotes", {"order_cost": "80", "price_share": "0.5",
                                            "drop table": "x"})
        self.assertEqual(settings.everything(self.conn), [("order_cost", "80")])
        self.assertEqual(settings.load(self.conn, "invoices"), {})


if __name__ == "__main__":
    unittest.main()
