"""Build the Markdown text of each report."""

from collections import defaultdict

from procurement import quotes, spend
from procurement.parsing import format_money


def table(headers, rows):
    """A Markdown table. Cells are turned into text; pipes are escaped."""
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for row in rows:
        lines.append("| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |")
    return "\n".join(lines)


def percent(value):
    return "-" if value is None else f"{value * 100:.1f}%"


def scorecards(cards):
    rows = [(c.name, c.lines, "-" if c.score is None else f"{c.score:.1f}", c.grade,
             *(percent(c.metrics[m]) for m in ("on_time", "quality", "fill", "price", "billing")))
            for c in cards]
    return "## Supplier scorecards\n\n" + table(
        ["Supplier", "Lines", "Score", "Grade", "On time", "Quality", "Fill",
         "Over contract", "Clean bills"], rows)


def spending(conn, start, end):
    parts = [f"## Spend\n\nTotal ordered: {format_money(spend.total(conn, start, end))}"]
    for dimension in ("category", "supplier", "item"):
        groups = spend.by(conn, dimension, start, end)
        classes = spend.abc_classes(groups)
        parts.append(f"### By {dimension}\n\n" + table(
            [dimension.title(), "Spend", "Lines", "Share", "Class"],
            [(g.name, format_money(g.spend_cents), g.lines, percent(g.share), classes[g.key])
             for g in groups]))
    parts.append("### By month\n\n" + table(
        ["Month", "Spend", "Lines"],
        [(g.name, format_money(g.spend_cents), g.lines)
         for g in spend.by(conn, "month", start, end)]))
    parts.append("### Supplier concentration\n\n" + table(
        ["Category", "Suppliers", "Largest", "Its share", "HHI"],
        [(c.category, c.suppliers, c.top_supplier, percent(c.top_share), c.hhi)
         for c in spend.concentration(conn, start, end)]))
    parts.append("### Off-contract spend\n\n" + table(
        ["Category", "Lines", "Spend", "Above contract price"],
        [(leak.category, leak.lines, format_money(leak.spend_cents),
          format_money(leak.extra_cents)) for leak in spend.off_contract(conn, start, end)]))
    return "\n\n".join(parts)


def invoice_problems(problems):
    grouped = defaultdict(lambda: [0, 0])
    for problem in problems:
        grouped[problem.kind][0] += 1
        grouped[problem.kind][1] += problem.cents
    return "## Three-way match problems\n\n" + table(
        ["Problem", "Count", "At risk"],
        [(kind, count, format_money(cents)) for kind, (count, cents) in sorted(grouped.items())])


def name_review(matches):
    """Typed names that nobody could be linked to."""
    rows = sorted(typed for typed, match in matches.items() if match.supplier_id is None)
    return "## Supplier names to review\n\n" + table(["Typed name"], [(name,) for name in rows])


def quote_comparison(conn, rfq_id, offers):
    item, annual = conn.execute(
        "SELECT i.description, r.annual_qty FROM rfqs r JOIN items i USING (item_id) "
        "WHERE r.rfq_id = ?", (rfq_id,)).fetchone()
    rows = []
    for offer in offers:
        cost = offer.cost
        rows.append((
            offer.name, offer.grade + (f" ({offer.blocked})" if offer.blocked else ""),
            f"${offer.list_price:,.2f}", cost.order_qty, f"${cost.per_unit:,.2f}",
            *(f"${part:,.0f}" for part in (
                cost.goods, cost.freight, cost.duty,
                cost.ordering + cost.holding + cost.rejects + cost.terms, cost.total))))
    best = quotes.recommend(offers)
    advice = f"Recommended: {best.name}" if best else "No supplier can be recommended"
    return f"## {rfq_id}: {annual:,} x {item} per year\n\n" + table(
        ["Supplier", "Grade", "List price", "Order size", "Landed/unit", "Goods",
         "Freight", "Duty", "Other", "Landed/year"], rows) + f"\n\n{advice}."
