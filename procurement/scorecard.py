"""Supplier scorecards: five measured facts turned into one score and grade."""

from collections import namedtuple

from procurement import matching

# metric -> (weight, value worth 0 points, value worth 100 points).
# In between, points rise in a straight line. These are judgement calls; change
# them to suit the business.
RULES = {
    "on_time": (30, 0.80, 0.98),
    "quality": (25, 0.95, 0.999),
    "fill": (15, 0.90, 1.00),
    "price": (15, 0.05, 0.00),  # 5% above contract earns nothing
    "billing": (15, 0.85, 0.99),
}
GRADES = [(85, "A"), (70, "B"), (55, "C"), (0, "D")]
MIN_LINES = 10  # with fewer lines, one late truck would decide the grade

Scorecard = namedtuple("Scorecard", "supplier_id name lines score grade metrics points")

# Only PO lines promised inside the period count, so an order that is not due
# yet cannot make a supplier look late.
DELIVERY_SQL = """
WITH due AS (
    SELECT p.po_line_id, p.supplier_id, p.quantity, p.promised_date,
           -- Delivery is only measured on goods; a service has no receipt.
           i.receipt_required AS goods
    FROM po_lines p JOIN items i USING (item_id)
    WHERE p.supplier_id IS NOT NULL AND p.promised_date BETWEEN :start AND :end
),
received AS (
    SELECT po_line_id, sum(quantity) AS quantity, sum(rejected) AS rejected,
           max(receipt_date) AS last_date
    FROM receipts WHERE receipt_date <= :end
    GROUP BY po_line_id
)
SELECT due.supplier_id,
       count(*) AS lines,
       -- Share of due lines whose last delivery met the promised date. A line
       -- with no delivery by the end of the period is overdue, so it is late.
       1.0 * sum(CASE WHEN goods THEN coalesce(received.last_date <= due.promised_date, 0) END)
           / nullif(sum(goods), 0) AS on_time,
       -- Average share of the ordered quantity that arrived (0 if nothing did).
       avg(CASE WHEN goods THEN min(1.0, 1.0 * coalesce(received.quantity, 0) / due.quantity)
           END) AS fill,
       -- Share of delivered units that passed inspection.
       1.0 - 1.0 * sum(CASE WHEN goods THEN received.rejected END)
           / sum(CASE WHEN goods THEN received.quantity END) AS quality
FROM due LEFT JOIN received USING (po_line_id)
GROUP BY due.supplier_id
"""

# Money spent compared with what the same lines cost at contract price. Where two
# contracts of the supplier overlap, the cheaper one is what we are entitled to.
PRICE_SQL = """
WITH priced AS (
    SELECT p.supplier_id, p.quantity, p.unit_price_cents,
           min(c.unit_price_cents) AS contract_cents
    FROM po_lines p
    JOIN contracts c ON c.supplier_id = p.supplier_id AND c.item_id = p.item_id
                    AND p.order_date BETWEEN c.start_date AND c.end_date
    WHERE p.promised_date BETWEEN :start AND :end
    GROUP BY p.po_line_id
)
SELECT supplier_id,
       1.0 * sum(quantity * unit_price_cents) / sum(quantity * contract_cents) - 1.0
           AS over_contract
FROM priced GROUP BY supplier_id
"""

BILLED_SQL = """
SELECT DISTINCT p.po_line_id, p.supplier_id
FROM po_lines p JOIN invoices i USING (po_line_id)
WHERE p.supplier_id IS NOT NULL AND p.promised_date BETWEEN :start AND :end
"""


def measure(conn, start, end, problems=None):
    """Return {supplier_id: {metric: value or None}} for the period.

    problems: the three-way match result, if the caller already has it.
    """
    period = {"start": start, "end": end}
    metrics = {}
    for row in conn.execute(DELIVERY_SQL, period):
        metrics[row["supplier_id"]] = {
            "lines": row["lines"], "on_time": row["on_time"], "fill": row["fill"],
            "quality": row["quality"], "price": None, "billing": None}

    for row in conn.execute(PRICE_SQL, period):
        metrics[row["supplier_id"]]["price"] = row["over_contract"]

    if problems is None:
        problems = matching.match_all(conn)
    bad_lines = {problem.po_line_id for problem in problems}
    billed, clean = {}, {}
    for line, supplier_id in conn.execute(BILLED_SQL, period):
        billed[supplier_id] = billed.get(supplier_id, 0) + 1
        clean[supplier_id] = clean.get(supplier_id, 0) + (line not in bad_lines)
    for supplier_id, count in billed.items():
        metrics[supplier_id]["billing"] = clean[supplier_id] / count
    return metrics


def points_for(value, zero, full):
    """Place a value on the straight line from zero (0 points) to full (100)."""
    share = (value - zero) / (full - zero)
    return 100 * min(1.0, max(0.0, share))


def score(metrics, rules=RULES):
    """Return (overall score or None, {metric: points}).

    A metric that could not be measured is left out and the other weights are
    scaled up, so a supplier is not punished for having no contract.
    """
    points = {name: points_for(metrics[name], zero, full)
              for name, (_, zero, full) in rules.items() if metrics[name] is not None}
    total_weight = sum(rules[name][0] for name in points)
    if not total_weight:
        return None, points
    return sum(rules[name][0] * earned for name, earned in points.items()) / total_weight, points


Part = namedtuple("Part", "metric value zero full points weight share earned")


def explain(card, rules=RULES):
    """One Part per metric: how the score was put together.

    share is the weight after the missing metrics were left out; earned is what
    the metric added to the score, so the earned column adds up to the score.
    """
    total_weight = sum(rules[name][0] for name in card.points)
    parts = []
    for name, (weight, zero, full) in rules.items():
        points = card.points.get(name)
        share = weight / total_weight if points is not None and total_weight else None
        parts.append(Part(name, card.metrics[name], zero, full, points, weight, share,
                          None if share is None else share * points))
    return parts


def with_weights(weights, rules=RULES):
    """The rules with other weights: {metric: weight}."""
    return {name: (weights[name], zero, full) for name, (_, zero, full) in rules.items()}


def grade_for(overall, lines, min_lines=MIN_LINES):
    if overall is None or lines < min_lines:
        return "NR"  # not rated
    # Grade the score as it is printed, so a "70.0" is never shown next to a C.
    overall = round(overall, 1)
    return next(letter for limit, letter in GRADES if overall >= limit)


def build(conn, start, end, problems=None, rules=RULES, min_lines=MIN_LINES):
    """Scorecards for every active supplier: rated ones first, best first."""
    names = dict(conn.execute("SELECT supplier_id, name FROM suppliers"))
    cards = []
    for supplier_id, metrics in measure(conn, start, end, problems).items():
        overall, points = score(metrics, rules)
        cards.append(Scorecard(
            supplier_id, names[supplier_id], metrics["lines"], overall,
            grade_for(overall, metrics["lines"], min_lines), metrics, points))
    cards.sort(key=lambda c: (c.grade == "NR", -(c.score or 0), c.supplier_id))
    return cards


DueLine = namedtuple("DueLine", "po_line_id item goods promised_date last_date ordered received "
                                "rejected price_cents contract_cents problems")

DUE_LINES_SQL = """
SELECT p.po_line_id, i.description, i.receipt_required, p.promised_date, r.last_date, p.quantity,
       coalesce(r.quantity, 0), coalesce(r.rejected, 0), p.unit_price_cents, min(c.unit_price_cents)
FROM po_lines p
JOIN items i USING (item_id)
LEFT JOIN (SELECT po_line_id, sum(quantity) AS quantity, sum(rejected) AS rejected,
                  max(receipt_date) AS last_date
           FROM receipts WHERE receipt_date <= :end GROUP BY po_line_id) r USING (po_line_id)
LEFT JOIN contracts c ON c.supplier_id = p.supplier_id AND c.item_id = p.item_id
                     AND p.order_date BETWEEN c.start_date AND c.end_date
WHERE p.supplier_id = :supplier AND p.promised_date BETWEEN :start AND :end
GROUP BY p.po_line_id
ORDER BY p.promised_date, p.po_line_id
"""


def due_lines(conn, supplier_id, start, end, problems):
    """The PO lines a scorecard was measured on, with the facts that count."""
    kinds = {}
    for problem in problems:
        kinds.setdefault(problem.po_line_id, []).append(problem.kind)
    rows = conn.execute(DUE_LINES_SQL, {"supplier": supplier_id, "start": start, "end": end})
    return [DueLine(*row, kinds.get(row[0], [])) for row in rows]
