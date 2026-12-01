import unittest

from procurement import spend
from tests.helpers import add_contract, add_po, empty_db

YEAR = ("2025-01-01", "2025-12-31")


class SpendTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)

    def groups(self, dimension):
        return [(g.name, g.spend_cents, g.lines) for g in spend.by(self.conn, dimension, *YEAR)]

    def test_groups_are_sorted_and_add_up(self):
        add_po(self.conn, "L1", item="I1", quantity=10, price=100)
        add_po(self.conn, "L2", item="I2", quantity=30, price=100, supplier="S2")
        add_po(self.conn, "L3", item="I2", quantity=5, price=100, supplier=None)
        self.assertEqual(self.groups("category"), [("Fasteners", 3500, 2), ("Metals", 1000, 1)])
        self.assertEqual(self.groups("supplier"), [
            ("Bolt Works LLC", 3000, 1), ("Acme Steel Inc", 1000, 1), (spend.UNLINKED, 500, 1)])
        for dimension in spend.GROUP_BY:
            found = spend.by(self.conn, dimension, *YEAR)
            self.assertEqual(sum(g.spend_cents for g in found), spend.total(self.conn, *YEAR))
            self.assertAlmostEqual(sum(g.share for g in found), 1.0)

    def test_months_are_in_date_order(self):
        add_po(self.conn, "L1", ordered="2025-03-01", quantity=900)
        add_po(self.conn, "L2", ordered="2025-02-28")
        self.assertEqual([g[0] for g in self.groups("month")], ["2025-02", "2025-03"])

    def test_period_ends_are_included(self):
        for line, day in (("L1", "2024-12-31"), ("L2", "2025-01-01"),
                          ("L3", "2025-12-31"), ("L4", "2026-01-01")):
            add_po(self.conn, line, ordered=day)
        self.assertEqual(spend.total(self.conn, *YEAR), 200000)

    def test_no_purchases(self):
        self.assertEqual(spend.total(self.conn, *YEAR), 0)
        self.assertEqual(self.groups("category"), [])

    def test_two_suppliers_with_one_name_stay_apart(self):
        self.conn.execute("UPDATE suppliers SET name = 'Acme Steel Inc'")
        add_po(self.conn, "L1", supplier="S1", quantity=30)
        add_po(self.conn, "L2", supplier="S2", quantity=10)
        found = spend.by(self.conn, "supplier", *YEAR)
        self.assertEqual([(g.key, g.spend_cents) for g in found], [("S1", 30000), ("S2", 10000)])
        self.assertEqual(spend.abc_classes(found), {"S1": "A", "S2": "A"})

    def test_lines_of_every_group_add_up_to_the_group(self):
        add_po(self.conn, "L1", quantity=10)
        add_po(self.conn, "L2", quantity=30, supplier="S2")
        add_po(self.conn, "L3", quantity=20, supplier=None)
        add_po(self.conn, "L4", quantity=99, item="I2", ordered="2025-06-01")
        for dimension in spend.GROUP_BY:
            for group in spend.by(self.conn, dimension, *YEAR):
                found = spend.lines(self.conn, dimension, group.key, *YEAR)
                self.assertEqual((sum(f.spend_cents for f in found), len(found)),
                                 (group.spend_cents, group.lines), (dimension, group.key))

    def test_unlinked_lines_show_the_typed_name_biggest_first(self):
        add_po(self.conn, "L1", supplier=None, quantity=1)
        add_po(self.conn, "L2", supplier=None, quantity=2)
        found = spend.lines(self.conn, "supplier", None, *YEAR)
        self.assertEqual([(f.po_line_id, f.supplier) for f in found], [("L2", "?"), ("L1", "?")])

    def test_unknown_dimension(self):
        with self.assertRaises(KeyError):
            spend.by(self.conn, "colour; DROP TABLE items", *YEAR)


class AbcTests(unittest.TestCase):
    def classes(self, *cents):
        groups = [spend.Group(i, str(i), value, 1, 0) for i, value in enumerate(cents)]
        return "".join(spend.abc_classes(groups).values())

    def test_group_that_crosses_80_percent_is_still_a(self):
        self.assertEqual(self.classes(70, 15, 10, 5), "AABC")

    def test_group_that_starts_exactly_at_80_percent_is_b(self):
        # As floats 0.7 + 0.1 is 0.7999..., which used to make the third group an A.
        self.assertEqual(self.classes(70, 10, 10, 10), "AABB")

    def test_group_that_starts_exactly_at_95_percent_is_c(self):
        self.assertEqual(self.classes(80, 15, 5), "ABC")

    def test_nothing_spent(self):
        self.assertEqual(self.classes(), "")


class ConcentrationTests(unittest.TestCase):
    def test_hhi(self):
        conn = empty_db()
        self.addCleanup(conn.close)
        add_po(conn, "L1", supplier="S1", quantity=75)
        add_po(conn, "L2", supplier="S2", quantity=25)
        add_po(conn, "L3", supplier=None, quantity=999)
        add_po(conn, "L4", supplier="S2", item="I2")
        fasteners, metals = spend.concentration(conn, *YEAR)
        self.assertEqual((fasteners.category, fasteners.hhi), ("Fasteners", 10000))
        self.assertEqual((metals.top_supplier, metals.suppliers, metals.hhi),
                         ("Acme Steel Inc", 2, 75 ** 2 + 25 ** 2))


class OffContractTests(unittest.TestCase):
    def setUp(self):
        self.conn = empty_db()
        self.addCleanup(self.conn.close)
        add_contract(self.conn, "C1", supplier="S1", price=1000, end="2025-06-30")

    def leaks(self):
        return [tuple(leak) for leak in spend.off_contract(self.conn, *YEAR)]

    def test_other_supplier_while_contract_is_live(self):
        add_po(self.conn, "L1", supplier="S2", price=1100)
        self.assertEqual(self.leaks(), [("Metals", 1, 110000, 10000)])

    def test_contract_supplier_is_never_a_leak(self):
        add_po(self.conn, "L1", supplier="S1", price=5000)
        self.assertEqual(self.leaks(), [])

    def test_expired_contract_and_uncontracted_item(self):
        add_po(self.conn, "L1", supplier="S2", ordered="2025-07-01")
        add_po(self.conn, "L2", supplier="S2", item="I2")
        self.assertEqual(self.leaks(), [])

    def test_two_contracts_do_not_count_a_line_twice(self):
        add_contract(self.conn, "C2", supplier="S1", price=950)
        add_po(self.conn, "L1", supplier="S2", price=1000)
        self.assertEqual(self.leaks(), [("Metals", 1, 100000, 5000)])

    def test_cheaper_outside_the_contract_is_negative(self):
        add_po(self.conn, "L1", supplier="S2", price=900)
        self.assertEqual(self.leaks()[0][3], -10000)


if __name__ == "__main__":
    unittest.main()
