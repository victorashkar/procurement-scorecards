"""Three-way match: does the invoice agree with the order and the delivery?

For each PO line we compare
    purchase order  - what we agreed to pay
    receipts        - what arrived and was accepted
    invoices        - what the supplier asks us to pay
and list every disagreement before the money leaves.
"""

import re
from collections import defaultdict, namedtuple

# po_line_id, kind of problem, and the cents at risk
Problem = namedtuple("Problem", "po_line_id kind cents invoice_id")

PRICE = "PRICE"            # billed above the PO price
QUANTITY = "QUANTITY"      # billed for more than was accepted
OVER_ORDER = "OVER_ORDER"  # accepted and billed for more than was ordered
DUPLICATE = "DUPLICATE"    # the same bill sent twice
NO_RECEIPT = "NO_RECEIPT"  # billed, nothing received


def match_all(conn, price_tolerance=0.01, qty_tolerance=0.0):
    """Check every invoiced PO line. Returns a list of Problems."""
    accepted = dict(conn.execute(
        "SELECT po_line_id, sum(quantity - rejected) FROM receipts GROUP BY po_line_id"))
    invoices = defaultdict(list)
    for row in conn.execute("SELECT * FROM invoices ORDER BY invoice_date, invoice_id"):
        invoices[row["po_line_id"]].append(row)
    problems = []
    for po in conn.execute("SELECT po_line_id, quantity, unit_price_cents FROM po_lines"):
        line = po["po_line_id"]
        if line in invoices:
            problems += match_line(po, accepted.get(line), invoices[line],
                                   price_tolerance, qty_tolerance)
    return problems


def match_line(po, accepted, invoices, price_tolerance, qty_tolerance):
    """Check one PO line. accepted is None when nothing was received at all."""
    line, po_cents = po["po_line_id"], po["unit_price_cents"]
    if accepted is None:
        return [Problem(line, NO_RECEIPT, value(inv), inv["invoice_id"]) for inv in invoices]

    problems = []
    unique = []
    for invoice in invoices:
        billed = sum(earlier["quantity"] for earlier in unique)
        over_billed = billed + invoice["quantity"] > accepted
        if any(is_repeat(invoice, earlier, over_billed) for earlier in unique):
            problems.append(Problem(line, DUPLICATE, value(invoice), invoice["invoice_id"]))
        else:
            unique.append(invoice)

    for invoice in unique:
        over = invoice["unit_price_cents"] - po_cents
        if over > po_cents * price_tolerance:
            problems.append(
                Problem(line, PRICE, over * invoice["quantity"], invoice["invoice_id"]))

    # Duplicates are left out here so one mistake is not reported twice.
    billed = sum(invoice["quantity"] for invoice in unique)
    extra = billed - accepted
    if extra > accepted * qty_tolerance:
        problems.append(Problem(line, QUANTITY, extra * po_cents, unique[-1]["invoice_id"]))
    # Units billed beyond the delivery are already in QUANTITY; the rest of what
    # is above the order was delivered, but nobody asked for it.
    unordered = min(billed, accepted) - po["quantity"]
    if unordered > po["quantity"] * qty_tolerance:
        problems.append(Problem(line, OVER_ORDER, unordered * po_cents, unique[-1]["invoice_id"]))
    return problems


def is_repeat(invoice, earlier, over_billed):
    """Same invoice number apart from punctuation, or a look-alike bill.

    Two equal bills are normal when an order arrives in two equal shipments,
    so a look-alike only counts if it bills for more than was accepted.
    """
    if plain(invoice["invoice_number"]) == plain(earlier["invoice_number"]):
        return True
    return (over_billed
            and invoice["quantity"] == earlier["quantity"]
            and invoice["unit_price_cents"] == earlier["unit_price_cents"])


def plain(number):
    """'INV-0042' and 'inv 0042' are the same number."""
    return re.sub(r"[^a-z0-9]", "", number.lower())


def value(invoice):
    return invoice["quantity"] * invoice["unit_price_cents"]
