"""What to raise with a supplier at the next review, with the evidence.

Each scorecard metric that earned less than half its points becomes a point to
raise, and so does every open billing problem and a falling score. Money comes
first: points that can be put in dollars are sorted by them, the rest follow.
"""

from collections import namedtuple

from procurement.parsing import format_money

# A metric below this many points (of 100) is worth raising.
RAISE_BELOW = 50

Action = namedtuple("Action", "topic evidence ask cents")


def actions(card, lines, problems, drop=None):
    """The Actions for one supplier.

    card: its Scorecard; lines: scorecard.due_lines for the same period;
    problems: three-way match Problems; drop: trend.drop of its score history.
    """
    found = []
    weak = {name for name, points in card.points.items() if points < RAISE_BELOW}
    goods = [line for line in lines if line.goods]

    if "on_time" in weak:
        late = [line for line in goods if not line.last_date or line.last_date > line.promised_date]
        found.append(Action(
            "Late deliveries", f"{len(late)} of {len(goods)} lines came after the promised date "
            "or not at all", "Ask for the cause and a date by which deliveries are on time again.",
            None))
    if "fill" in weak:
        short = sum(max(0, line.ordered - line.received) for line in goods)
        found.append(Action(
            "Short deliveries", f"{short:,} ordered units never arrived",
            "Ask whether the missing units will come or the orders should be cut.", None))
    if "quality" in weak:
        rejected = sum(line.rejected for line in goods)
        cents = sum(line.rejected * line.price_cents for line in goods)
        found.append(Action(
            "Rejected units", f"{rejected:,} units failed inspection",
            "Ask for the root cause and a corrective action plan.", cents))
    over = [(line.ordered * (line.price_cents - line.contract_cents), line) for line in lines
            if line.contract_cents is not None and line.price_cents > line.contract_cents]
    if "price" in weak and over:
        found.append(Action(
            "Prices above contract", f"{counted(over, 'line')} ordered above the contract price",
            "Ask for a credit for the difference and check how the orders were priced.",
            sum(cents for cents, _ in over)))
    own = {line.po_line_id for line in lines}
    billing = [problem for problem in problems if problem.po_line_id in own]
    if billing:
        found.append(Action(
            "Wrong invoices", "three-way match problems on "
            f"{counted({p.invoice_id for p in billing}, 'invoice')} for "
            f"{counted({p.po_line_id for p in billing}, 'line')}",
            "Ask for credit notes or corrected invoices before they are paid.",
            sum(problem.cents for problem in billing)))
    if drop is not None:
        found.append(Action(
            "Falling score", f"the score fell {drop:.1f} points in the latest quarter",
            "Ask what changed in their business.", None))
    return sorted(found, key=lambda action: (action.cents is None, -(action.cents or 0)))


def counted(things, word):
    return f"{len(things)} {word}{'' if len(things) == 1 else 's'}"


def summary(action):
    """One sentence, for a report or an email."""
    money = f" ({format_money(action.cents)})" if action.cents else ""
    return f"{action.topic}: {action.evidence}{money}. {action.ask}"
