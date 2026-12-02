"""Purchase price variance (PPV): what we paid against a standard price.

    PPV = units bought x (price paid - standard price)

Above zero is unfavourable (we paid more). Two standards are common:

    contract    the cheapest contract for the item that was live on the order
                date, whoever holds it. Shows money lost by not using contracts
                or by suppliers charging above them.
    last year   the item's average price over the same days a year earlier.
                Shows inflation and negotiation together; an item not bought
                then has no standard and is left out.

Per item, PPV against last year equals the price and mix parts of
spend_change.split, because both value the new units at the old average.
"""

from collections import namedtuple

from procurement import spend, spend_change

Variance = namedtuple("Variance", "item_id item units spend_cents standard_cents ppv_cents")

STANDARDS = {"contract": "contract price", "last_year": "last year's average price"}

AGAINST_CONTRACT_SQL = """
WITH priced AS (
    SELECT p.item_id, p.quantity, p.unit_price_cents, min(c.unit_price_cents) AS standard
    FROM po_lines p
    JOIN contracts c ON c.item_id = p.item_id AND p.order_date BETWEEN c.start_date AND c.end_date
    WHERE p.order_date BETWEEN :start AND :end
    GROUP BY p.po_line_id
)
SELECT item_id, sum(quantity), sum(quantity * unit_price_cents), sum(quantity * standard)
FROM priced GROUP BY item_id
"""

AGAINST_LAST_YEAR_SQL = """
WITH standard AS (
    SELECT item_id, 1.0 * sum(quantity * unit_price_cents) / sum(quantity) AS price
    FROM po_lines WHERE order_date BETWEEN :base_start AND :base_end
    GROUP BY item_id
)
SELECT p.item_id, sum(p.quantity), sum(p.quantity * p.unit_price_cents),
       sum(p.quantity) * standard.price
FROM po_lines p JOIN standard USING (item_id)
WHERE p.order_date BETWEEN :start AND :end
GROUP BY p.item_id
"""


def by_item(conn, standard, start, end):
    """One Variance per item that has a standard, most unfavourable first.

    standard_cents is what the units would have cost at the standard price,
    rounded to the cent.
    """
    if standard not in STANDARDS:
        raise ValueError(f"standard must be one of {', '.join(STANDARDS)}")
    if standard == "contract":
        rows = conn.execute(AGAINST_CONTRACT_SQL, {"start": start, "end": end})
    else:
        base_start, base_end = spend_change.same_days_year_before(start, end)
        rows = conn.execute(AGAINST_LAST_YEAR_SQL, {"start": start, "end": end,
                                                    "base_start": base_start,
                                                    "base_end": base_end})
    names = dict(conn.execute("SELECT item_id, description FROM items"))
    found = [Variance(item_id, names[item_id], units, paid, round(at_standard),
                      paid - round(at_standard))
             for item_id, units, paid, at_standard in rows]
    return sorted(found, key=lambda v: (-v.ppv_cents, v.item_id))


def total(variances):
    """All items together, as one Variance."""
    sums = [sum(column) for column in zip(*(v[2:] for v in variances))] or [0] * 4
    return Variance(None, "All items", *sums)


def uncovered_spend(conn, start, end, variances):
    """Spend in the period that has no standard price, in cents."""
    return spend.total(conn, start, end) - sum(v.spend_cents for v in variances)
