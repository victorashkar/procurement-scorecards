import unittest

from procurement import kraljic
from tests.helpers import add_po, empty_db

YEAR = ("2025-01-01", "2025-12-31")


class KraljicTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        self.conn.execute("INSERT INTO suppliers VALUES ('S3', 'Far Away Ltd', 'CN', 60)")

    def placed(self):
        return {p.category: p for p in kraljic.positions(self.conn, *YEAR)}

    def test_risk_by_hand(self):
        # Metals: $3,000 at home with S1, $1,000 abroad with S3.
        # HHI = 75^2 + 25^2 = 6,250; imports 25%; risk (0.625 + 0.25) / 2 = 0.4375.
        add_po(self.conn, "L1", "S1", "I1", 300, 1000)
        add_po(self.conn, "L2", "S3", "I1", 100, 1000)
        metals = self.placed()["Metals"]
        self.assertEqual((metals.suppliers, metals.hhi), (2, 6250))
        self.assertAlmostEqual(metals.import_share, 0.25)
        self.assertAlmostEqual(metals.risk, 0.4375)
        self.assertEqual(metals.share, 1.0)
        self.assertEqual(metals.quadrant, "leverage")

    def test_four_quadrants(self):
        add_po(self.conn, "L1", "S3", "I1", 100, 10000)   # Metals: big, one foreign supplier
        add_po(self.conn, "L2", "S1", "I2", 100, 100)     # Fasteners: small, one home supplier
        self.assertEqual(self.placed()["Metals"].quadrant, "strategic")
        # One supplier alone gives risk (1 + 0) / 2 = 0.5, which counts as high.
        self.assertEqual(self.placed()["Fasteners"].quadrant, "bottleneck")
        add_po(self.conn, "L3", "S2", "I2", 100, 100)
        self.assertEqual(self.placed()["Fasteners"].quadrant, "non-critical")
        add_po(self.conn, "L4", "S1", "I1", 900, 10000)
        add_po(self.conn, "L5", "S2", "I1", 900, 10000)
        self.assertEqual(self.placed()["Metals"].quadrant, "leverage")

    def test_impact_line_is_the_average_share(self):
        add_po(self.conn, "L1", "S1", "I1", 100, 1000)
        add_po(self.conn, "L2", "S2", "I2", 100, 1000)
        # Exactly the average share counts as high impact.
        self.assertEqual({p.quadrant for p in self.placed().values()}, {"strategic"})

    def test_unlinked_and_out_of_period_orders_are_left_out(self):
        add_po(self.conn, "L1", None, "I1", 100, 1000)
        add_po(self.conn, "L2", "S1", "I1", 100, 1000, ordered="2024-06-01")
        self.assertEqual(kraljic.positions(self.conn, *YEAR), [])


if __name__ == "__main__":
    unittest.main()
