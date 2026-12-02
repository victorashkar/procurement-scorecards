"""Three-way match: does the invoice agree with the order and the delivery?

For each PO line we compare
    purchase order  - what we agreed to pay
    receipts        - what arrived and was accepted
    invoices        - what the supplier asks us to pay
and list every disagreement before the money leaves. A service has no receipt,
so its bills are compared with the order alone (two-way match).
"""

import re
from collections import defaultdict, namedtuple

from procurement.parsing import format_money

# po_line_id, kind of problem, and the cents at risk
Problem = namedtuple("Problem", "po_line_id kind cents invoice_id")

PRICE = "PRICE"
QUANTITY = "QUANTITY"
OVER_ORDER = "OVER_ORDER"
DUPLICATE = "DUPLICATE"
NO_RECEIPT = "NO_RECEIPT"
KINDS = {
    PRICE: "billed above the order price",
    QUANTITY: "billed for more than was accepted",
    OVER_ORDER: "accepted and billed for more than was ordered",
    DUPLICATE: "the same bill sent twice",
    NO_RECEIPT: "billed, nothing received",
}

# How far a bill may be off before it is held.
#   price_share  - share of the PO price a unit may be billed above it
#   price_cents  - and at most this many cents above the order on one invoice;
#                  a price variance must be inside both limits to pass
#   qty_share    - share of the accepted or ordered quantity billed beyond it
# Accounts payable teams often say "the lesser of 1% or $100".
Tolerances = namedtuple("Tolerances", "price_share price_cents qty_share")
TOLERANCES = Tolerances(price_share=0.01, price_cents=10_000, qty_share=0.0)


def match_all(conn, tolerances=TOLERANCES):
    """Check every invoiced PO line. Returns a list of Problems."""
    accepted = dict(conn.execute(
        "SELECT po_line_id, sum(quantity - rejected) FROM receipts GROUP BY po_line_id"))
    invoices = defaultdict(list)
    for row in conn.execute("SELECT * FROM invoices ORDER BY invoice_date, invoice_id"):
        invoices[row["po_line_id"]].append(row)
    problems = []
    for po in conn.execute("SELECT po_line_id, quantity, unit_price_cents, receipt_required "
                           "FROM po_lines JOIN items USING (item_id)"):
        line = po["po_line_id"]
        if line in invoices:
            problems += match_line(po, accepted.get(line), invoices[line], tolerances)
    return problems


LineFacts = namedtuple("LineFacts", "po receipts invoices bills problems")


def line_facts(conn, po_line_id, tolerances=TOLERANCES):
    """Order, receipts, invoices and problems of one PO line, or None."""
    po = conn.execute(
        "SELECT p.*, i.description, i.receipt_required, s.name "
        "FROM po_lines p JOIN items i USING (item_id) "
        "LEFT JOIN suppliers s USING (supplier_id) WHERE po_line_id = ?", (po_line_id,)).fetchone()
    if po is None:
        return None
    receipts = conn.execute("SELECT * FROM receipts WHERE po_line_id = ? "
                            "ORDER BY receipt_date, receipt_id", (po_line_id,)).fetchall()
    invoices = conn.execute("SELECT * FROM invoices WHERE po_line_id = ? "
                            "ORDER BY invoice_date, invoice_id", (po_line_id,)).fetchall()
    accepted = sum(r["quantity"] - r["rejected"] for r in receipts) if receipts else None
    problems = match_line(po, accepted, invoices, tolerances) if invoices else []
    return LineFacts(po, receipts, invoices, sort_bills(invoices, billable(po, accepted)),
                     problems)


def match_line(po, accepted, invoices, tolerances):
    """Check one PO line. accepted is None when nothing was received at all."""
    line, po_cents = po["po_line_id"], po["unit_price_cents"]
    accepted = billable(po, accepted)
    bills = sort_bills(invoices, accepted)
    if accepted is None:
        return [Problem(line, NO_RECEIPT, value(bill), bill["invoice_id"])
                for bill in bills.unique + bills.repeats]

    problems = [Problem(line, DUPLICATE, value(bill), bill["invoice_id"])
                for bill in bills.repeats]
    for invoice in bills.unique:
        over = invoice["unit_price_cents"] - po_cents
        at_risk = over * invoice["quantity"]
        if over > po_cents * tolerances.price_share or at_risk > tolerances.price_cents:
            problems.append(Problem(line, PRICE, at_risk, invoice["invoice_id"]))

    if not bills.unique:
        return problems
    last = bills.unique[-1]["invoice_id"]
    extra = bills.net - accepted
    if extra > accepted * tolerances.qty_share:
        problems.append(Problem(line, QUANTITY, extra * po_cents, last))
    # Units billed beyond the delivery are already in QUANTITY; the rest of what
    # is above the order was delivered, but nobody asked for it.
    unordered = min(bills.net, accepted) - po["quantity"]
    if unordered > po["quantity"] * tolerances.qty_share:
        problems.append(Problem(line, OVER_ORDER, unordered * po_cents, last))
    return problems


def billable(po, accepted):
    """Units the supplier may bill: those accepted, or for a service those ordered."""
    return accepted if po["receipt_required"] else po["quantity"]


# unique: bills that count; repeats: bills sent twice; cancelled: bills and the
# credit notes that cancel them; net: units billed, less the credited ones.
Bills = namedtuple("Bills", "unique repeats cancelled net")


def sort_bills(invoices, accepted):
    """Sort the invoices of one PO line, in date order, into what they mean.

    A credit note (negative quantity) with the same quantity and price as a bill
    cancels it: suppliers correct a wrong bill by crediting all of it and billing
    again. Any other credit note gives back units and lowers what is billed.
    """
    bills = [invoice for invoice in invoices if invoice["quantity"] > 0]
    credits = [invoice for invoice in invoices if invoice["quantity"] < 0]
    cancelled, partial = [], []
    for credit in credits:
        match = next((bill for bill in bills if bill["quantity"] == -credit["quantity"]
                      and bill["unit_price_cents"] == credit["unit_price_cents"]), None)
        if match is None:
            partial.append(credit)
        else:
            bills.remove(match)
            cancelled += [match, credit]
    credited = sum(credit["quantity"] for credit in partial)

    unique, repeats = [], []
    for invoice in bills:
        billed = sum(earlier["quantity"] for earlier in unique) + credited
        covered = accepted is not None and billed >= accepted
        if any(is_repeat(invoice, earlier, covered) for earlier in unique):
            repeats.append(invoice)
        else:
            unique.append(invoice)
    net = sum(invoice["quantity"] for invoice in unique) + credited
    return Bills(unique, repeats, cancelled, net)


def is_repeat(invoice, earlier, covered):
    """Same invoice number apart from punctuation, or a look-alike bill.

    Two equal bills are normal when an order arrives in two equal shipments,
    so a look-alike only counts when the bills before it already cover all
    that was accepted. Otherwise part of it is owed, and only the units above
    the delivery are wrong (a QUANTITY problem).
    """
    if plain(invoice["invoice_number"]) == plain(earlier["invoice_number"]):
        return True
    return (covered
            and invoice["quantity"] == earlier["quantity"]
            and invoice["unit_price_cents"] == earlier["unit_price_cents"])


def plain(number):
    """'INV-0042' and 'inv 0042' are the same number."""
    return re.sub(r"[^a-z0-9]", "", number.lower())


def explain(facts):
    """One sentence per problem with the numbers that caused it."""
    po = facts.po
    accepted = billable(po, sum(r["quantity"] - r["rejected"] for r in facts.receipts))
    received = "were accepted" if po["receipt_required"] else "were ordered (a service)"
    invoices = {invoice["invoice_id"]: invoice for invoice in facts.invoices}
    billed = facts.bills.net
    sentences = []
    for problem in facts.problems:
        invoice = invoices[problem.invoice_id]
        number, price = invoice["invoice_number"], invoice["unit_price_cents"]
        sentences.append({
            NO_RECEIPT: f"{number} bills {invoice['quantity']} units, but no receipt was recorded.",
            DUPLICATE: f"{number} repeats an earlier bill for the same {invoice['quantity']} units "
                       f"at {format_money(price)}.",
            PRICE: f"{number} bills {format_money(price)} a unit; the order says "
                   f"{format_money(po['unit_price_cents'])}.",
            QUANTITY: f"After repeats and credit notes {billed} units are billed, but {accepted} "
                      f"{received}.",
            OVER_ORDER: f"{min(billed, accepted)} units are accepted and billed, but "
                        f"{po['quantity']} were ordered.",
        }[problem.kind])
    return sentences


def role(facts, invoice):
    """How the match counted one invoice of the line, in words."""
    if invoice in facts.bills.cancelled:
        return "cancelled by a credit note" if invoice["quantity"] > 0 else "cancels a bill"
    if invoice in facts.bills.repeats:
        return "repeat, not counted"
    if invoice["quantity"] < 0:
        return "credit note, gives back units"
    return "counted"


def value(invoice):
    return invoice["quantity"] * invoice["unit_price_cents"]
