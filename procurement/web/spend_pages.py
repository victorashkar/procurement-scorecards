"""Spend: where the money goes, and the lines behind each total."""

from flask import Blueprint, g, render_template, request, url_for

from procurement import db, spend
from procurement.web import charts
from procurement.web.export import csv_file, dollars
from procurement.web.inputs import choice, period

pages = Blueprint("spend", __name__, url_prefix="/spend")

CHART_ROWS = 12


def asked():
    return (choice(request.args, "by", "Group by", list(spend.GROUP_BY)),
            period(request.args, db.period(g.conn)))


@pages.get("/")
def show():
    dimension, chosen = asked()
    groups = spend.by(g.conn, dimension, *chosen)
    chart = charts.bars(
        [(group.name, group.spend_cents, lines_link(dimension, group.key, chosen))
         for group in groups[:CHART_ROWS]], charts.whole_dollars)
    return render_template(
        "spend.html", period=chosen, dimension=dimension, dimensions=list(spend.GROUP_BY),
        groups=groups, classes=spend.abc_classes(groups) if dimension != "month" else {},
        total=spend.total(g.conn, *chosen), chart=chart, chart_rows=CHART_ROWS,
        concentration=spend.concentration(g.conn, *chosen),
        leaks=spend.off_contract(g.conn, *chosen))


@pages.get("/spend.csv")
def export():
    dimension, chosen = asked()
    groups = spend.by(g.conn, dimension, *chosen)
    classes = spend.abc_classes(groups) if dimension != "month" else {}
    return csv_file(f"spend_by_{dimension}", [dimension, "spend_usd", "lines", "share", "class"], [
        (group.name, dollars(group.spend_cents), group.lines, round(group.share, 6),
         classes.get(group.key)) for group in groups])


@pages.get("/lines")
def lines():
    dimension, chosen = asked()
    key = request.args.get("key") or None
    return render_template(
        "spend_lines.html", period=chosen, dimension=dimension, key=key,
        lines=spend.lines(g.conn, dimension, key, *chosen))


@pages.get("/lines.csv")
def export_lines():
    dimension, chosen = asked()
    found = spend.lines(g.conn, dimension, request.args.get("key") or None, *chosen)
    return csv_file("po_lines", ["po_line", "order_date", "supplier", "item", "quantity",
                                 "unit_price_usd", "spend_usd"], [
        (*line[:5], dollars(line.price_cents), dollars(line.spend_cents)) for line in found])


def lines_link(dimension, key, chosen):
    return url_for("spend.lines", by=dimension, key=key, start=chosen.start, end=chosen.end)
