"""Cost-ratio rating: what a supplier's mistakes cost, next to what we bought.

    SPI = (purchases + cost of mistakes) / purchases

SPI is the supplier performance index. 1.00 means no mistakes cost us anything;
1.04 means every dollar bought really costs $1.04. Unlike weighted points it
needs no weights, but it does need an honest cost for each kind of mistake, and
it is hard on suppliers of small orders: a late $50 order costs as much staff
time as a late $50,000 one.
"""

from collections import namedtuple

from procurement import matching

# Dollars per event, and the share of the unit price lost per rejected unit.
EventCosts = namedtuple("EventCosts", "late_line bad_invoice reject_share")
DEFAULTS = EventCosts(late_line=150.0, bad_invoice=60.0, reject_share=0.5)

Rating = namedtuple("Rating", "supplier_id name lines purchases late_cost invoice_cost "
                              "reject_cost spi")

# One row per due PO line. Goods with nothing received by the end are late; a
# service has no receipt, so it is never counted late.
LINES_SQL = """
SELECT p.supplier_id, p.po_line_id, p.quantity, p.unit_price_cents,
       i.receipt_required AND coalesce(max(r.receipt_date) > p.promised_date, 1) AS late,
       coalesce(sum(r.rejected), 0) AS rejected
FROM po_lines p
JOIN items i USING (item_id)
LEFT JOIN receipts r ON r.po_line_id = p.po_line_id AND r.receipt_date <= :end
WHERE p.supplier_id IS NOT NULL AND p.promised_date BETWEEN :start AND :end
GROUP BY p.po_line_id
"""


def rate(conn, start, end, problems=None, costs=DEFAULTS):
    """Ratings of every supplier with due lines, lowest SPI first.

    A price above the contract is not a mistake cost: purchases hold it already.
    """
    if problems is None:
        problems = matching.match_all(conn)
    wrong_invoices = {}
    for problem in problems:
        wrong_invoices.setdefault(problem.po_line_id, set()).add(problem.invoice_id)
    names = dict(conn.execute("SELECT supplier_id, name FROM suppliers"))
    sums = {}
    for row in conn.execute(LINES_SQL, {"start": start, "end": end}):
        price = row["unit_price_cents"] / 100
        line = (1, row["quantity"] * price, row["late"] * costs.late_line,
                len(wrong_invoices.get(row["po_line_id"], ())) * costs.bad_invoice,
                row["rejected"] * price * costs.reject_share)
        before = sums.get(row["supplier_id"], (0,) * len(line))
        sums[row["supplier_id"]] = tuple(map(sum, zip(before, line)))
    ratings = []
    for supplier_id, (lines, purchases, late, invoice, reject) in sums.items():
        mistakes = late + invoice + reject
        ratings.append(Rating(supplier_id, names[supplier_id], lines, purchases, late, invoice,
                              reject, (purchases + mistakes) / purchases if purchases else None))
    return sorted(ratings, key=lambda r: (r.spi is None, r.spi or 0, r.supplier_id))


def ranks(ordered_ids):
    """{id: place in the list, starting at 1}."""
    return {supplier_id: place for place, supplier_id in enumerate(ordered_ids, 1)}


def rank_agreement(first, second):
    """Spearman's rank correlation of two orderings of the same ids.

    1 means the same order, -1 the reverse. None below two ids.
    """
    count = len(first)
    if count < 2:
        return None
    a, b = ranks(first), ranks(second)
    gaps = sum((a[key] - b[key]) ** 2 for key in a)
    return 1 - 6 * gaps / (count * (count ** 2 - 1))
