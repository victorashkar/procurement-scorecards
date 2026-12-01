"""Three-way match problems, and one page per PO line that shows why."""

from collections import Counter

from flask import Blueprint, abort, g, render_template, request

from procurement import matching
from procurement.web import charts
from procurement.web.export import csv_file, dollars
from procurement.web.inputs import choice, number

pages = Blueprint("invoices", __name__, url_prefix="/invoices")

ALL = "all"
PAGE_ROWS = 300


def tolerances():
    return {
        "price_tolerance": number(request.args, "price_tolerance", "Price tolerance",
                                  matching.PRICE_TOLERANCE, 0, 1),
        "qty_tolerance": number(request.args, "qty_tolerance", "Quantity tolerance",
                                matching.QTY_TOLERANCE, 0, 1),
    }


def found():
    """(all problems, the chosen kind, problems of that kind with the most money first)."""
    kind = choice(request.args, "kind", "Problem", [ALL, *matching.KINDS])
    problems = matching.match_all(g.conn, **tolerances())
    shown = [problem for problem in problems if kind in (ALL, problem.kind)]
    return problems, kind, sorted(shown, key=lambda p: (-p.cents, p.po_line_id))


def suppliers():
    """{po_line_id: supplier name, as typed if it is not linked}."""
    return dict(g.conn.execute("SELECT po_line_id, coalesce(s.name, p.supplier_name) "
                               "FROM po_lines p LEFT JOIN suppliers s USING (supplier_id)"))


@pages.get("/")
def show():
    problems, kind, shown = found()
    money, counts = Counter(), Counter()
    for problem in problems:
        money[problem.kind] += problem.cents
        counts[problem.kind] += 1
    return render_template(
        "invoices.html", kinds=matching.KINDS, all_kinds=ALL, kind=kind, counts=counts,
        shown=shown, rows=shown[:PAGE_ROWS], supplier_of=suppliers(), settings=tolerances(),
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
    settings = tolerances()
    facts = matching.line_facts(g.conn, po_line_id, **settings)
    if facts is None:
        abort(404)
    return render_template("line.html", facts=facts, settings=settings,
                           sentences=matching.explain(facts))
