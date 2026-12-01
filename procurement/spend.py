"""Spend analysis: where the money goes and where it leaks.

Spend here means ordered value: quantity x unit price on PO lines. Every query
takes a period, and order dates on both ends count.
"""

from collections import namedtuple

# key is the id behind the name, so two suppliers called the same stay apart.
Group = namedtuple("Group", "key name spend_cents lines share")

UNLINKED = "(unlinked supplier)"

# dimension -> (SQL key, SQL name)
GROUP_BY = {
    "category": ("i.category", "i.category"),
    "supplier": ("p.supplier_id", f"coalesce(s.name, '{UNLINKED}')"),
    "month": ("substr(p.order_date, 1, 7)", "substr(p.order_date, 1, 7)"),
    "item": ("i.item_id", "i.description"),
}


def total(conn, start, end):
    return conn.execute(
        "SELECT coalesce(sum(quantity * unit_price_cents), 0) FROM po_lines "
        "WHERE order_date BETWEEN ? AND ?", (start, end)).fetchone()[0]


def by(conn, dimension, start, end):
    """Spend per category, supplier, month or item, biggest first.

    Months come back in date order.
    """
    key, name = GROUP_BY[dimension]
    order = "name" if dimension == "month" else "spend DESC, name"
    rows = conn.execute(f"""
        SELECT {key} AS key, {name} AS name, sum(p.quantity * p.unit_price_cents) AS spend,
               count(*) AS lines
        FROM po_lines p
        JOIN items i USING (item_id)
        LEFT JOIN suppliers s USING (supplier_id)
        WHERE p.order_date BETWEEN ? AND ?
        GROUP BY 1 ORDER BY {order}""", (start, end)).fetchall()
    everything = sum(row["spend"] for row in rows)
    return [Group(row["key"], row["name"], row["spend"], row["lines"],
                  row["spend"] / everything if everything else 0.0) for row in rows]


Line = namedtuple("Line", "po_line_id order_date supplier item quantity price_cents spend_cents")


def lines(conn, dimension, key, start, end):
    """The PO lines inside one group of by(), biggest first."""
    column, _ = GROUP_BY[dimension]
    return [Line(*row) for row in conn.execute(f"""
        SELECT p.po_line_id, p.order_date, coalesce(s.name, p.supplier_name), i.description,
               p.quantity, p.unit_price_cents, p.quantity * p.unit_price_cents AS spend
        FROM po_lines p
        JOIN items i USING (item_id)
        LEFT JOIN suppliers s USING (supplier_id)
        WHERE p.order_date BETWEEN ? AND ? AND {column} IS ?
        ORDER BY spend DESC, p.po_line_id""", (start, end, key))]


def abc_classes(groups):
    """{key: class} by the Pareto split: A = first 80% of spend, B = next 15%, C = the tail.

    groups must be sorted biggest first. A group is classed by where it starts,
    so the one that crosses the 80% line is still an A. Whole cents keep a group
    that starts exactly on a line from landing on the wrong side of it.
    """
    everything = sum(group.spend_cents for group in groups)
    classes, before = {}, 0
    for group in groups:
        share_before = before * 100
        classes[group.key] = ("A" if share_before < 80 * everything else
                               "B" if share_before < 95 * everything else "C")
        before += group.spend_cents
    return classes


Concentration = namedtuple("Concentration", "category suppliers top_supplier top_share hhi")


def concentration(conn, start, end):
    """How dependent each category is on few suppliers.

    HHI (Herfindahl-Hirschman Index) adds up the squared percentage shares:
    10,000 means a single supplier, near 0 means many small ones. Unlinked POs
    are left out because we do not know whose they are.
    """
    rows = conn.execute("""
        SELECT category, name, spend, sum(spend) OVER (PARTITION BY category) AS whole
        FROM (SELECT i.category, s.name, sum(p.quantity * p.unit_price_cents) AS spend
              FROM po_lines p JOIN items i USING (item_id) JOIN suppliers s USING (supplier_id)
              WHERE p.order_date BETWEEN ? AND ?
              GROUP BY i.category, s.supplier_id)
        ORDER BY category, spend DESC, name""", (start, end))
    per_category = {}
    for row in rows:
        share = row["spend"] / row["whole"] if row["whole"] else 0.0
        per_category.setdefault(row["category"], []).append((row["name"], share))
    result = [
        Concentration(category, len(shares), shares[0][0], shares[0][1],
                      round(sum((share * 100) ** 2 for _, share in shares)))
        for category, shares in per_category.items()]
    return sorted(result, key=lambda c: -c.hhi)


Leak = namedtuple("Leak", "category lines spend_cents extra_cents")

# A line leaks when the item had a live contract but was bought from another
# supplier. The cheapest live contract is the fair comparison.
OFF_CONTRACT_SQL = """
WITH priced AS (
    SELECT p.po_line_id, i.category, p.quantity, p.unit_price_cents,
           min(c.unit_price_cents) AS contract_cents,
           max(c.supplier_id = p.supplier_id) AS on_contract
    FROM po_lines p
    JOIN items i USING (item_id)
    JOIN contracts c ON c.item_id = p.item_id
                    AND p.order_date BETWEEN c.start_date AND c.end_date
    WHERE p.supplier_id IS NOT NULL AND p.order_date BETWEEN ? AND ?
    GROUP BY p.po_line_id
)
SELECT category, count(*) AS lines, sum(quantity * unit_price_cents) AS spend,
       sum(quantity * (unit_price_cents - contract_cents)) AS extra
FROM priced WHERE NOT on_contract
GROUP BY category ORDER BY extra DESC, category
"""


def off_contract(conn, start, end):
    """Off-contract ("maverick") spend per category. extra_cents is what it cost
    above the contract price; it is negative when the other supplier was cheaper."""
    return [Leak(*row) for row in conn.execute(OFF_CONTRACT_SQL, (start, end))]
