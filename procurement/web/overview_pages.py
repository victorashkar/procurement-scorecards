"""The first page: one number per area, and where to look next."""

from flask import Blueprint, g, render_template, request, url_for

from procurement import db, matching, scorecard, spend
from procurement.parsing import format_money
from procurement.web import charts
from procurement.web.inputs import period

pages = Blueprint("overview", __name__)


@pages.get("/")
def show():
    chosen = period(request.args, db.period(g.conn))
    problems = matching.match_all(g.conn)
    cards = scorecard.build(g.conn, *chosen, problems)
    months = spend.by(g.conn, "month", *chosen)
    categories = spend.by(g.conn, "category", *chosen)
    leaks = spend.off_contract(g.conn, *chosen)
    total = spend.total(g.conn, *chosen)
    off_contract = sum(leak.spend_cents for leak in leaks)
    unlinked = g.conn.execute(
        "SELECT count(DISTINCT supplier_name) FROM po_lines WHERE supplier_id IS NULL").fetchone()[0]
    facts = [
        ("Ordered", format_money(total)),
        ("Suppliers used", len({card.supplier_id for card in cards})),
        ("Rated D", sum(card.grade == "D" for card in cards)),
        ("Off contract", format_money(off_contract)),
        ("Billing problems", f"{len(problems):,}"),
        ("Billed in error", format_money(sum(problem.cents for problem in problems))),
        ("Names to review", unlinked),
    ]
    return render_template(
        "overview.html", period=chosen, facts=facts,
        month_chart=charts.line([(m.name, m.spend_cents) for m in months], whole_dollars),
        category_chart=charts.bars([(c.name, c.spend_cents, None) for c in categories],
                                   whole_dollars))


def whole_dollars(cents):
    return f"${cents / 100:,.0f}"
