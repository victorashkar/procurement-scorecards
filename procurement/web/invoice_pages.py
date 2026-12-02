"""Three-way match problems, and one page per PO line that shows why."""

from collections import Counter

from flask import Blueprint, abort, g, render_template, request

from procurement import matching
from procurement.web import charts, saved
from procurement.web.export import csv_file, dollars
from procurement.web.inputs import choice, number

pages = Blueprint("invoices", __name__, url_prefix="/invoices")

GROUP = "invoices"
ALL = "all"
PAGE_ROWS = 300


def tolerances(values):
    default = matching.TOLERANCES
    return matching.Tolerances(
        price_share=number(values, "price_share", "Price tolerance", default.price_share, 0, 1),
        price_cents=round(100 * number(values, "price_limit", "Price limit per invoice",
                                       default.price_cents / 100, 0, 1e9)),
        qty_share=number(values, "qty_share", "Quantity tolerance", default.qty_share, 0, 1))


def asked_tolerances():
    return tolerances(saved.values(GROUP))


def query(chosen):
    """The tolerances as they are typed in the form, for links and the CSV."""
    return {"price_share": chosen.price_share, "price_limit": chosen.price_cents / 100,
            "qty_share": chosen.qty_share}


def found():
    """(all problems, the chosen kind, problems of that kind with the most money first)."""
    kind = choice(request.args, "kind", "Problem", [ALL, *matching.KINDS])
    problems = matching.match_all(g.conn, asked_tolerances())
    shown = [problem for problem in problems if kind in (ALL, problem.kind)]
    return problems, kind, sorted(shown, key=lambda p: (-p.cents, p.po_line_id))


def suppliers():
    """{po_line_id: supplier name, as typed if it is not linked}."""
    return dict(g.conn.execute("SELECT po_line_id, coalesce(s.name, p.supplier_name) "
                               "FROM po_lines p LEFT JOIN suppliers s USING (supplier_id)"))


@pages.get("/")
def show():
    problems, kind, shown = found()
    typed = query(asked_tolerances())
    money, counts = Counter(), Counter()
    for problem in problems:
        money[problem.kind] += problem.cents
        counts[problem.kind] += 1
    return render_template(
        "invoices.html", kinds=matching.KINDS, all_kinds=ALL, kind=kind, counts=counts,
        shown=shown, rows=shown[:PAGE_ROWS], supplier_of=suppliers(), settings=typed, savable=typed,
        chart=charts.bars([(matching.KINDS[k], money[k], None) for k in matching.KINDS],
                          charts.whole_dollars))


@pages.get("/problems.csv")
def export():
    _, _, shown = found()
    supplier_of = suppliers()
    return csv_file("invoice_problems", ["po_line", "supplier", "invoice", "problem",
                                         "at_risk_usd"], [
        (problem.po_line_id, supplier_of[problem.po_line_id], problem.invoice_id, problem.kind,
         dollars(problem.cents)) for problem in shown])


@pages.get("/<po_line_id>")
def line(po_line_id):
    chosen = asked_tolerances()
    facts = matching.line_facts(g.conn, po_line_id, chosen)
    if facts is None:
        abort(404)
    return render_template("line.html", facts=facts, tolerances=chosen, role=matching.role,
                           sentences=matching.explain(facts))


saved.add_save_route(pages, GROUP, tolerances)
