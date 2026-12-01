"""Supplier scorecards: five measured facts turned into one score and grade."""

from procurement import matching

# Only PO lines promised inside the period count, so an order that is not due
# yet cannot make a supplier look late.
DELIVERY_SQL = """
WITH due AS (
    SELECT po_line_id, supplier_id, quantity, promised_date
    FROM po_lines
    WHERE supplier_id IS NOT NULL AND promised_date BETWEEN :start AND :end
),
received AS (
    SELECT po_line_id, sum(quantity) AS quantity, sum(rejected) AS rejected,
           max(receipt_date) AS last_date
    FROM receipts WHERE receipt_date <= :end
    GROUP BY po_line_id
)
SELECT due.supplier_id,
       count(*) AS lines,
       -- Share of delivered lines whose last delivery met the promised date.
       1.0 * sum(received.last_date <= due.promised_date)
           / count(received.po_line_id) AS on_time,
       -- Average share of the ordered quantity that arrived (0 if nothing did).
       avg(min(1.0, 1.0 * coalesce(received.quantity, 0) / due.quantity)) AS fill,
       -- Share of delivered units that passed inspection.
       1.0 - 1.0 * sum(received.rejected) / sum(received.quantity) AS quality
FROM due LEFT JOIN received USING (po_line_id)
GROUP BY due.supplier_id
"""

# Money spent compared with what the same lines cost at contract price.
PRICE_SQL = """
SELECT p.supplier_id,
       1.0 * sum(p.quantity * p.unit_price_cents)
           / sum(p.quantity * c.unit_price_cents) - 1.0 AS over_contract
FROM po_lines p
JOIN contracts c ON c.supplier_id = p.supplier_id AND c.item_id = p.item_id
                AND p.order_date BETWEEN c.start_date AND c.end_date
WHERE p.promised_date BETWEEN :start AND :end
GROUP BY p.supplier_id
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
