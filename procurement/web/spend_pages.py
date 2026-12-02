"""Spend: where the money goes, and the lines behind each total."""

from flask import Blueprint, g, render_template, request, url_for

from procurement import db, kraljic, ppv, spend, spend_change
from procurement.web import charts
from procurement.web.export import csv_file, dollars
from procurement.web.inputs import InputError, choice, period, year_to_date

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


@pages.get("/change")
def change():
    base, current, changes = asked_change()
    return render_template("spend_change.html", base=base, period=current, changes=changes,
                           total=spend_change.total(changes))


@pages.get("/change.csv")
def export_change():
    _, _, changes = asked_change()
    return csv_file("spend_change", ["item", "before_usd", "after_usd", "volume_usd", "price_usd",
                                     "mix_usd", "new_usd", "dropped_usd"], [
        (row.item, *(dollars(cents) for cents in row[2:])) for row in changes])


@pages.get("/kraljic")
def matrix():
    chosen = period(request.args, db.period(g.conn))
    placed = kraljic.positions(g.conn, *chosen)
    groups = spend.by(g.conn, "category", *chosen)
    impact_line = kraljic.impact_line(len(placed))
    return render_template(
        "kraljic.html", period=chosen, positions=placed, quadrants=kraljic.QUADRANTS,
        impact_line=impact_line, risk_line=kraljic.RISK_LINE, home=kraljic.HOME_COUNTRY,
        classes=spend.abc_classes(groups),
        chart=charts.scatter([(p.category, p.share, p.risk) for p in placed], "Share of spend",
                             "Supply risk", impact_line, kraljic.RISK_LINE,
                             lambda share: f"{share:.0%}", lambda risk: f"{risk:.2f}",
                             ("bottleneck", "strategic", "non-critical", "leverage")))


@pages.get("/kraljic.csv")
def export_matrix():
    chosen = period(request.args, db.period(g.conn))
    return csv_file("kraljic", ["category", "spend_usd", "share", "suppliers", "hhi",
                                "import_share", "supply_risk", "quadrant"], [
        (p.category, dollars(p.spend_cents), round(p.share, 6), p.suppliers, p.hhi,
         round(p.import_share, 6), round(p.risk, 6), p.quadrant)
        for p in kraljic.positions(g.conn, *chosen)])


@pages.get("/ppv")
def price_variance():
    standard, chosen, variances = asked_ppv()
    worst = [v for v in variances if v.ppv_cents > 0][:CHART_ROWS]
    return render_template(
        "ppv.html", standard=standard, standards=ppv.STANDARDS, period=chosen,
        variances=variances, total=ppv.total(variances),
        uncovered=ppv.uncovered_spend(g.conn, *chosen, variances),
        base=spend_change.same_days_year_before(*chosen),
        chart=charts.bars([(v.item, v.ppv_cents, None) for v in worst], charts.whole_dollars))


@pages.get("/ppv.csv")
def export_ppv():
    standard, _, variances = asked_ppv()
    return csv_file(f"ppv_against_{standard}", ["item_id", "item", "units", "spend_usd",
                                                "at_standard_usd", "ppv_usd"], [
        (v.item_id, v.item, v.units, dollars(v.spend_cents), dollars(v.standard_cents),
         dollars(v.ppv_cents)) for v in variances])


def asked_ppv():
    standard = choice(request.args, "standard", "Standard price", ppv.STANDARDS)
    chosen = period(request.args, year_to_date(db.last_order(g.conn)))
    return standard, chosen, ppv.by_item(g.conn, standard, *chosen)


def asked_change():
    """The same days of the year before, unless the base period is chosen too."""
    current = period(request.args, year_to_date(db.last_order(g.conn)))
    base = period({"start": request.args.get("base_start", ""),
                   "end": request.args.get("base_end", "")},
                  spend_change.same_days_year_before(*current))
    if base.end >= current.start:
        raise InputError("The first period must end before the second one starts.")
    return base, current, spend_change.by_item(g.conn, base, current)


def lines_link(dimension, key, chosen):
    return url_for("spend.lines", by=dimension, key=key, start=chosen.start, end=chosen.end)
