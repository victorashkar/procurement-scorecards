"""Supplier scores per quarter, and a warning when the latest one fell."""

from collections import namedtuple
from datetime import date, timedelta

from procurement import matching, scorecard

# Points. A smaller drop can come from one or two late lines in a quarter.
WARNING_DROP = 10.0

QuarterScore = namedtuple("QuarterScore", "quarter score lines")


def quarters(start, end):
    """[(name, first day, last day)] of the calendar quarters that lie fully inside."""
    day, stop, found = date.fromisoformat(start), date.fromisoformat(end), []
    first = date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)
    while True:
        following = date(first.year + first.month // 10, (first.month + 2) % 12 + 1, 1)
        last = following - timedelta(days=1)
        if last > stop:
            return found
        if first >= day:
            found.append((f"{first.year} Q{(first.month + 2) // 3}",
                          first.isoformat(), last.isoformat()))
        first = following


def by_supplier(conn, start, end, problems=None, rules=scorecard.RULES, min_lines=1):
    """{supplier_id: [QuarterScore]}; score is None below min_lines."""
    if problems is None:
        problems = matching.match_all(conn)
    spans = quarters(start, end)
    result = {}
    for index, (name, first, last) in enumerate(spans):
        for card in scorecard.build(conn, first, last, problems, rules, min_lines):
            history = result.setdefault(
                card.supplier_id, [QuarterScore(quarter, None, 0) for quarter, _, _ in spans])
            score = card.score if card.lines >= min_lines else None
            history[index] = QuarterScore(name, score, card.lines)
    return result


def drop(history):
    """Points lost between the last two quarters that have a score, if it is worth
    a warning, else None."""
    scores = [entry.score for entry in history if entry.score is not None]
    if len(scores) < 2 or scores[-2] - scores[-1] < WARNING_DROP:
        return None
    return scores[-2] - scores[-1]
