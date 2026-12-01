"""Spend analysis: where the money goes and where it leaks.

Spend here means ordered value: quantity x unit price on PO lines. Every query
takes a period, and order dates on both ends count.
"""

from collections import namedtuple

Group = namedtuple("Group", "name spend_cents lines share")

UNLINKED = "(unlinked supplier)"

GROUP_BY = {
    "category": "i.category",
    "supplier": f"coalesce(s.name, '{UNLINKED}')",
    "month": "substr(p.order_date, 1, 7)",
    "item": "i.description",
}


def total(conn, start, end):
    return conn.execute(
        "SELECT coalesce(sum(quantity * unit_price_cents), 0) FROM po_lines "
        "WHERE order_date BETWEEN ? AND ?", (start, end)).fetchone()[0]


def by(conn, dimension, start, end):
    """Spend per category, supplier, month or item, biggest first.

    Months come back in date order.
    """
    column = GROUP_BY[dimension]
    order = "name" if dimension == "month" else "spend DESC, name"
    rows = conn.execute(f"""
        SELECT {column} AS name, sum(p.quantity * p.unit_price_cents) AS spend,
               count(*) AS lines
        FROM po_lines p
        JOIN items i USING (item_id)
        LEFT JOIN suppliers s USING (supplier_id)
        WHERE p.order_date BETWEEN ? AND ?
        GROUP BY {column} ORDER BY {order}""", (start, end)).fetchall()
    everything = sum(row["spend"] for row in rows)
    return [Group(row["name"], row["spend"], row["lines"],
                  row["spend"] / everything if everything else 0.0) for row in rows]
