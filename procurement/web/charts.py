"""Charts as SVG text, drawn on the server so the pages need no JavaScript.

Every mark has a <title>, which browsers show when the pointer rests on it.
"""

from html import escape

from markupsafe import Markup

# Told apart by most colour-blind readers; used in this order, never repeated.
COLOURS = ("#2a78d6", "#1baf7a", "#eda100", "#4a3aaa", "#e34948", "#008300", "#8a8880")
WIDTH = 760
LABEL_WIDTH = 210
VALUE_WIDTH = 110


def bars(rows, show):
    """Horizontal bars. rows: (label, value, link or None); show: value -> text."""
    largest = max((value for _, value, _ in rows), default=0)
    if largest <= 0:
        return Markup('<p class="notice">Nothing to draw.</p>')
    room = WIDTH - LABEL_WIDTH - VALUE_WIDTH
    parts = []
    for index, (label, value, link) in enumerate(rows):
        top = index * 26
        length = room * max(value, 0) / largest
        mark = (f'<text x="{LABEL_WIDTH - 10}" y="{top + 17}" text-anchor="end">'
                f'{escape(shorten(label))}</text>'
                f'<rect x="{LABEL_WIDTH}" y="{top + 5}" width="{length:.1f}" height="16" rx="3" '
                f'fill="{COLOURS[0]}"><title>{escape(label)}: {escape(show(value))}</title></rect>'
                f'<text x="{LABEL_WIDTH + length + 8:.1f}" y="{top + 17}">{escape(show(value))}'
                '</text>')
        parts.append(f'<a href="{escape(link)}">{mark}</a>' if link else mark)
    return svg(len(rows) * 26 + 4, parts)


def stacked_bars(rows, names, show):
    """Horizontal bars cut into named parts. rows: (label, [one value per name]).

    Parts are drawn from zero, so every value must be zero or more.
    """
    totals = [sum(values) for _, values in rows]
    largest = max(totals, default=0)
    if largest <= 0:
        return Markup('<p class="notice">Nothing to draw.</p>')
    room = WIDTH - LABEL_WIDTH - VALUE_WIDTH
    parts = []
    for index, (label, values) in enumerate(rows):
        top, left = index * 30, float(LABEL_WIDTH)
        parts.append(f'<text x="{LABEL_WIDTH - 10}" y="{top + 19}" text-anchor="end">'
                     f'{escape(shorten(label))}</text>')
        for name, value, colour in zip(names, values, COLOURS):
            length = room * value / largest
            parts.append(f'<rect x="{left:.1f}" y="{top + 5}" width="{max(0, length - 1):.1f}" '
                         f'height="20" fill="{colour}"><title>{escape(label)}, {escape(name)}: '
                         f'{escape(show(value))}</title></rect>')
            left += length
        parts.append(f'<text x="{left + 8:.1f}" y="{top + 19}">{escape(show(totals[index]))}</text>')
    return legend(names) + svg(len(rows) * 30 + 4, parts)


def line(points, show, low=None, high=None):
    """One line over time. points: (label, value or None); None leaves a gap."""
    values = [value for _, value in points if value is not None]
    if not values:
        return Markup('<p class="notice">Nothing to draw.</p>')
    low = 0 if low is None else low
    high = max(values) if high is None else high
    span = (high - low) or 1
    left, top, width, height = 90, 14, WIDTH - 110, 160
    step = width / max(1, len(points) - 1)

    def place(index, value):
        return left + index * step, top + height * (1 - (value - low) / span)

    parts = []
    for value in (low, low + span / 2, high):
        _, y = place(0, value)
        parts.append(f'<line x1="{left}" x2="{left + width}" y1="{y:.1f}" y2="{y:.1f}" '
                     f'class="grid"/><text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">'
                     f'{escape(show(value))}</text>')
    pen, path = "M", []
    for index, (_, value) in enumerate(points):
        if value is None:
            pen = "M"
            continue
        x, y = place(index, value)
        path.append(f"{pen}{x:.1f} {y:.1f}")
        pen = "L"
    parts.append(f'<path d="{" ".join(path)}" fill="none" stroke="{COLOURS[0]}" stroke-width="2"/>')
    every = max(1, (len(points) + 7) // 8)  # at most eight labels fit side by side
    for index, (label, value) in enumerate(points):
        if index % every == 0:
            parts.append(f'<text x="{left + index * step:.1f}" y="{top + height + 20}" '
                         f'text-anchor="middle">{escape(label)}</text>')
        if value is not None:
            x, y = place(index, value)
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{COLOURS[0]}">'
                         f'<title>{escape(label)}: {escape(show(value))}</title></circle>')
    return svg(top + height + 28, parts)


def whole_dollars(cents):
    return f"${cents / 100:,.0f}"


def legend(names):
    items = "".join(f'<li><span style="background:{colour}"></span>{escape(name)}</li>'
                    for name, colour in zip(names, COLOURS))
    return Markup(f'<ul class="legend">{items}</ul>')


def shorten(label, longest=30):
    return label if len(label) <= longest else label[:longest - 3] + "..."


def svg(height, parts):
    return Markup(f'<svg class="chart" viewBox="0 0 {WIDTH} {height}" role="img">'
                  f'{"".join(parts)}</svg>')
