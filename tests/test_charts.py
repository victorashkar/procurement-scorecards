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


class ScatterTests(unittest.TestCase):
    def draw(self, points, x_line=0.5, y_line=0.5):
        return str(charts.scatter(points, "x", "y", x_line, y_line, str, str, "ABCD"))

    def places(self, svg):
        return [(float(x), float(y)) for x, y in re.findall(r'cx="([\d.]+)" cy="([\d.]+)"', svg)]

    def test_dots_sit_on_the_right_side_of_the_lines(self):
        svg = self.draw([("low", 0.1, 0.1), ("high", 0.9, 0.9)])
        dashed_x = float(re.search(r'<line x1="([\d.]+)" x2="\1"[^>]*stroke-dasharray', svg)[1])
        (low_x, low_y), (high_x, high_y) = self.places(svg)
        self.assertLess(low_x, dashed_x)
        self.assertGreater(high_x, dashed_x)
        self.assertGreater(low_y, high_y)  # higher values are drawn nearer the top

    def test_origin_and_scale(self):
        (origin, top_right) = self.places(self.draw([("o", 0, 0), ("t", 1, 1)], 1, 1))
        self.assertEqual(origin, (70, 314))
        # The largest value sits at 1 / 1.1 of the plot, leaving room for its label.
        self.assertAlmostEqual(top_right[0], 70 + (charts.WIDTH - 230) / 1.1, places=1)

    def test_is_well_formed_and_escaped(self):
        svg = self.draw([("a & <b>", 0.2, 0.3)])
        xml.dom.minidom.parseString(svg)
        self.assertNotIn("<b>", svg)
        self.assertIn("Nothing to draw", self.draw([]))


if __name__ == "__main__":
    unittest.main()
