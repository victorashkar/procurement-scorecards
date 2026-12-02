import unittest
from decimal import Decimal

from procurement import parsing


class MoneyTests(unittest.TestCase):
    def test_symbols_and_thousands_separators(self):
        self.assertEqual(parsing.parse_money(" $1,234.50 "), 123450)

    def test_half_a_cent_rounds_up(self):
        self.assertEqual(parsing.to_cents(Decimal("1.005")), 101)

    def test_rejects_bad_amounts(self):
        for bad in ("", "abc", "-5.00", "NaN", "Infinity"):
            with self.subTest(bad), self.assertRaises(ValueError):
                parsing.parse_money(bad)

    def test_format_is_the_reverse_of_parse(self):
        for cents in (0, 5, 99, 100, 123450, 98765432):
            self.assertEqual(parsing.parse_money(parsing.format_money(cents)), cents)

    def test_negative_format(self):
        self.assertEqual(parsing.format_money(-1205), "-$12.05")


class DateTests(unittest.TestCase):
    def test_both_formats_give_iso(self):
        self.assertEqual(parsing.parse_date("2025-03-31"), "2025-03-31")
        self.assertEqual(parsing.parse_date("3/31/2025"), "2025-03-31")

    def test_impossible_dates(self):
        for bad in ("2025-02-30", "13/01/2025", "soon", "", "1/2"):
            with self.subTest(bad), self.assertRaises(ValueError):
                parsing.parse_date(bad)


class NumberTests(unittest.TestCase):
    def test_quantity_must_be_positive_and_whole(self):
        self.assertEqual(parsing.parse_quantity("1,200"), 1200)
        for bad in ("0", "-1", "2.5", ""):
            with self.subTest(bad), self.assertRaises(ValueError):
                parsing.parse_quantity(bad)

    def test_credit_quantity_may_be_negative_but_not_zero(self):
        self.assertEqual(parsing.parse_credit_quantity(" -1,200"), -1200)
        self.assertEqual(parsing.parse_credit_quantity("40"), 40)
        for bad in ("0", "-0", "--3", "-", "-2.5"):
            with self.subTest(bad), self.assertRaises(ValueError):
                parsing.parse_credit_quantity(bad)

    def test_count_allows_zero(self):
        self.assertEqual(parsing.parse_count("0"), 0)

    def test_rate_accepts_fraction_or_percent(self):
        self.assertEqual(Decimal(parsing.parse_rate("4.5%")), Decimal("0.045"))
        self.assertEqual(parsing.parse_rate("0.045"), "0.045")
        for bad in ("-1%", "x", "NaN"):
            with self.subTest(bad), self.assertRaises(ValueError):
                parsing.parse_rate(bad)

    def test_text_is_required(self):
        with self.assertRaises(ValueError):
            parsing.parse_text("   ")


if __name__ == "__main__":
    unittest.main()
