import re
import unittest
import xml.dom.minidom

from procurement.web import charts


def widths(svg):
    return [float(w) for w in re.findall(r'<rect [^>]*?width="([\d.]+)"', str(svg))]


class BarTests(unittest.TestCase):
    def test_length_is_in_proportion_to_the_value(self):
        longest, half = widths(charts.bars([("a", 200, None), ("b", 100, None)], str))
        self.assertAlmostEqual(longest, charts.WIDTH - charts.LABEL_WIDTH - charts.VALUE_WIDTH)
        self.assertAlmostEqual(half, longest / 2)

    def test_names_cannot_add_markup(self):
        svg = str(charts.bars([("<script>x</script>", 1, '"><b>')], str))
        self.assertNotIn("<script>", svg)
        self.assertNotIn("<b>", svg)

    def test_nothing_to_draw(self):
        for rows in ([], [("a", 0, None)]):
            self.assertIn("Nothing to draw", charts.bars(rows, str))


class StackedTests(unittest.TestCase):
    def test_parts_and_total(self):
        svg = charts.stacked_bars([("x", [60, 40]), ("y", [50, 0])], ["goods", "freight"], str)
        room = charts.WIDTH - charts.LABEL_WIDTH - charts.VALUE_WIDTH
        # One pixel of each part is the gap to the next.
        self.assertEqual(widths(svg), [room * 0.6 - 1, room * 0.4 - 1, room * 0.5 - 1, 0])
        self.assertIn(">100<", str(svg))
        self.assertIn("freight</li>", str(svg))


class LineTests(unittest.TestCase):
    def heights(self, *args, **limits):
        return [float(y) for y in re.findall(r'cy="([\d.]+)"', str(charts.line(*args, **limits)))]

    def test_low_is_at_the_bottom_and_high_at_the_top(self):
        self.assertEqual(self.heights([("a", 0), ("b", 50), ("c", 100)], str), [174, 94, 14])

    def test_gap_for_a_missing_value(self):
        svg = str(charts.line([("a", 1), ("b", None), ("c", 2)], str))
        self.assertEqual(svg.count("<circle"), 2)
        self.assertEqual(re.search(r'path d="([^"]*)"', svg)[1].count("M"), 2)

    def test_one_point_and_no_points(self):
        self.assertEqual(len(self.heights([("a", 5)], str)), 1)
        self.assertIn("Nothing to draw", charts.line([("a", None)], str))

    def test_is_well_formed(self):
        xml.dom.minidom.parseString(str(charts.line([("a & b", 1), ("c", 2)], str)))


if __name__ == "__main__":
    unittest.main()
