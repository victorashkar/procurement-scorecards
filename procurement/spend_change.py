"""Why did spend change between two periods?

Each item's change is split into parts that add up to it exactly:

    volume   we bought more or fewer units, at the old average price
    price    the same supplier charges another price, on the new quantity
    mix      we moved between suppliers that had different prices; a supplier
             that is new for the item is compared with the old average price

Items bought in one period only have no old or new price, so they are listed as
new or dropped. Amounts are in cents, as floats (average prices are not whole).
"""

from collections import defaultdict, namedtuple
from datetime import date

Change = namedtuple("Change", "item_id item before after volume price mix new dropped")

PURCHASES_SQL = """
SELECT p.item_id, i.description, coalesce(p.supplier_id, p.supplier_name) AS seller,
       sum(p.quantity) AS quantity, sum(p.quantity * p.unit_price_cents) AS spend
FROM po_lines p JOIN items i USING (item_id)
WHERE p.order_date BETWEEN ? AND ?
GROUP BY p.item_id, seller
"""


def by_item(conn, base, current):
    """One Change per item bought in either period, biggest movement first."""
    names, old, new = {}, defaultdict(dict), defaultdict(dict)
    for period, bought in ((base, old), (current, new)):
        for row in conn.execute(PURCHASES_SQL, period):
            names[row["item_id"]] = row["description"]
            bought[row["item_id"]][row["seller"]] = (row["quantity"], row["spend"])
    changes = [split(item_id, name, old.get(item_id, {}), new.get(item_id, {}))
               for item_id, name in names.items()]
    return sorted(changes, key=lambda c: (-abs(c.after - c.before), c.item_id))


def split(item_id, name, old, new):
    """old and new: {seller: (quantity, spend)} of one item."""
    before, after = (sum(spend for _, spend in bought.values()) for bought in (old, new))
    if not old:
        return Change(item_id, name, 0, after, 0, 0, 0, after, 0)
    if not new:
        return Change(item_id, name, before, 0, 0, 0, 0, 0, -before)
    old_units, new_units = (sum(units for units, _ in bought.values()) for bought in (old, new))
    old_average = before / old_units
    volume = (new_units - old_units) * old_average
    price = mix = 0.0
    for seller, (units, spend) in new.items():
        # What these units would have cost at the seller's old price.
        at_old_price = units * old[seller][1] / old[seller][0] if seller in old else spend
        price += spend - at_old_price
        mix += at_old_price - units * old_average
    return Change(item_id, name, before, after, volume, price, mix, 0, 0)


def total(changes):
    """All items together, as one Change."""
    sums = [sum(column) for column in zip(*(change[2:] for change in changes))]
    return Change(None, "All items", *(sums or [0] * 7))


def same_days_year_before(start, end):
    return _year_before(start), _year_before(end)


def _year_before(day):
    day = date.fromisoformat(day)
    if (day.month, day.day) == (2, 29):
        day = day.replace(day=28)
    return day.replace(year=day.year - 1).isoformat()
