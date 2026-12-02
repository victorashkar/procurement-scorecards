"""Kraljic matrix: place each category by profit impact and supply risk.

Profit impact is the category's share of spend. Supply risk cannot be read
from orders directly, so it is estimated from two facts the data holds:

    concentration  HHI / 10,000: 1 when one supplier has all of it
    import share   share of the category's spend with suppliers abroad

    supply risk = average of the two, from 0 to 1

A category is high impact when its share is at least the average share (so a
single category is), and high risk at 0.5 or more. The four quadrants call for
different work:

    strategic     high impact, high risk   partner, plan for failure
    leverage      high impact, low risk    tender, use buying power
    bottleneck    low impact, high risk    secure supply, find alternatives
    non-critical  low impact, low risk     simplify, catalogues, cards

ABC classes (spend.abc_classes) use the first axis only.
"""

from collections import namedtuple

from procurement import spend

HOME_COUNTRY = "US"  # spend is in US dollars, so "abroad" means outside the US
RISK_LINE = 0.5

QUADRANTS = {
    "strategic": "partner closely and plan for a supplier failing",
    "leverage": "tender and use buying power",
    "bottleneck": "secure supply and look for other suppliers",
    "non-critical": "simplify buying: catalogues, cards, fewer orders",
}

Position = namedtuple("Position", "category spend_cents share suppliers hhi import_share "
                                  "risk quadrant")

IMPORTS_SQL = """
SELECT i.category,
       sum(CASE WHEN s.country != :home THEN p.quantity * p.unit_price_cents ELSE 0 END)
           AS abroad,
       sum(p.quantity * p.unit_price_cents) AS spend
FROM po_lines p JOIN items i USING (item_id) JOIN suppliers s USING (supplier_id)
WHERE p.order_date BETWEEN :start AND :end
GROUP BY i.category
"""


def positions(conn, start, end, home=HOME_COUNTRY):
    """One Position per category with linked spend, biggest spend first.

    Unlinked orders are left out: their supplier and country are unknown.
    """
    concentration = {row.category: row for row in spend.concentration(conn, start, end)}
    rows = conn.execute(IMPORTS_SQL, {"home": home, "start": start, "end": end}).fetchall()
    everything = sum(row["spend"] for row in rows)
    if not everything:
        return []
    found = []
    for row in rows:
        spread = concentration[row["category"]]
        share = row["spend"] / everything
        imports = row["abroad"] / row["spend"] if row["spend"] else 0.0
        risk = (spread.hhi / 10_000 + imports) / 2
        found.append(Position(row["category"], row["spend"], share, spread.suppliers,
                              spread.hhi, imports, risk,
                              quadrant(share >= impact_line(len(rows)), risk >= RISK_LINE)))
    return sorted(found, key=lambda p: (-p.spend_cents, p.category))


def impact_line(categories):
    """The average share of spend: categories at or above it are high impact."""
    return 1 / categories if categories else 0.0


def quadrant(high_impact, high_risk):
    if high_impact:
        return "strategic" if high_risk else "leverage"
    return "bottleneck" if high_risk else "non-critical"
