"""Rows that loaded but look wrong, for a person to check.

The loader refuses rows that cannot be read. These rows can be read, but a
fact in them contradicts another one: a delivery before its order, or a price
far from what the item usually costs. They stay in the data, because such
things do happen; the analysis is only as good as they are.
"""

from collections import namedtuple
from statistics import median

# A price this many times above or below the item's median price is suspect:
# often a price per box typed as a price per unit, or a slipped decimal point.
PRICE_FACTOR = 5

Finding = namedtuple("Finding", "rule record detail")

DATE_CHECKS = {
    "promised before ordered": """
        SELECT po_line_id, 'promised ' || promised_date || ', ordered ' || order_date
        FROM po_lines WHERE promised_date < order_date""",
    "received before ordered": """
        SELECT r.receipt_id, 'received ' || r.receipt_date || ' for ' || p.po_line_id
               || ', ordered ' || p.order_date
        FROM receipts r JOIN po_lines p USING (po_line_id)
        WHERE r.receipt_date < p.order_date""",
    "billed before ordered": """
        SELECT i.invoice_id, 'billed ' || i.invoice_date || ' for ' || p.po_line_id
               || ', ordered ' || p.order_date
        FROM invoices i JOIN po_lines p USING (po_line_id)
        WHERE i.invoice_date < p.order_date""",
    "contract ends before it starts": """
        SELECT contract_id, start_date || ' to ' || end_date
        FROM contracts WHERE end_date < start_date""",
}


def run(conn, factor=PRICE_FACTOR):
    """Every Finding, rule by rule."""
    findings = [Finding(rule, record, detail)
                for rule, sql in DATE_CHECKS.items()
                for record, detail in conn.execute(sql)]
    return findings + unusual_prices(conn, factor)


def unusual_prices(conn, factor=PRICE_FACTOR):
    """PO lines priced factor times above or below the item's median price."""
    prices = {}
    for item_id, cents in conn.execute(
            "SELECT item_id, unit_price_cents FROM po_lines"):
        prices.setdefault(item_id, []).append(cents)
    usual = {item_id: median(values) for item_id, values in prices.items()}
    found = []
    for line, item_id, cents in conn.execute(
            "SELECT po_line_id, item_id, unit_price_cents FROM po_lines ORDER BY po_line_id"):
        typical = usual[item_id]
        if cents > typical * factor or cents * factor < typical:
            found.append(Finding(
                "price far from the usual", line,
                f"${cents / 100:,.2f} a unit; the median for {item_id} is ${typical / 100:,.2f}"))
    return found

