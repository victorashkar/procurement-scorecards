"""Supplier scorecards, and why each supplier got its score."""

from flask import Blueprint, abort, g, render_template, request

from procurement import cost_ratio, db, delivery, matching, review, scorecard, trend
from procurement.web import charts, saved
from procurement.web.export import csv_file, dollars
from procurement.web.inputs import InputError, number, period, whole_number

pages = Blueprint("suppliers", __name__, url_prefix="/suppliers")

GROUP = "suppliers"
QUARTER_LINES = 3  # a quarter with fewer lines gets no point in the trend
CHART_ROWS = 12

METRIC_NAMES = {"on_time": "On time", "quality": "Quality", "fill": "Fill",
                "price": "Over contract", "billing": "Clean bills"}


def asked_rules(values):
    weights = {name: whole_number(values, f"weight_{name}", f"Weight of {label}",
                                  scorecard.RULES[name][0], 0, 100)
               for name, label in METRIC_NAMES.items()}
    if not any(weights.values()):
        raise InputError("At least one weight must be above 0.")
    return scorecard.with_weights(weights)


def link_values(chosen, rules):
    """The settings of this page, to carry over to the next one."""
    return {"start": chosen.start, "end": chosen.end,
            **{f"weight_{name}": rule[0] for name, rule in rules.items()}}


def min_lines(values):
    return whole_number(values, "min_lines", "Lines needed for a grade", scorecard.MIN_LINES,
                        1, 1000)


def check_settings(values):
    asked_rules(values)
    min_lines(values)


def asked_cards():
    values = saved.values(GROUP)
    chosen = period(values, db.period(g.conn))
    rules, minimum = asked_rules(values), min_lines(values)
    problems = matching.match_all(g.conn)
    cards = scorecard.build(g.conn, *chosen, problems, rules, minimum)
    return chosen, rules, minimum, problems, cards


@pages.get("/")
def show():
    chosen, rules, minimum, _, cards = asked_cards()
    grades = [(grade, sum(card.grade == grade for card in cards)) for grade in "ABCD"]
    links = {**link_values(chosen, rules), "min_lines": minimum}
    return render_template(
        "suppliers.html", period=chosen, rules=rules, min_lines=minimum, cards=cards,
        metric_names=METRIC_NAMES, links=links, savable=saved.pick(GROUP, links),
        chart=charts.bars([(f"Grade {grade}", count, None) for grade, count in grades], str))


@pages.get("/suppliers.csv")
def export():
    _, _, _, _, cards = asked_cards()
    return csv_file("supplier_scorecards",
                    ["supplier_id", "supplier", "lines", "score", "grade", *METRIC_NAMES],
                    [(card.supplier_id, card.name, card.lines,
                      None if card.score is None else round(card.score, 1), card.grade,
                      *(None if card.metrics[name] is None else round(card.metrics[name], 6)
                        for name in METRIC_NAMES)) for card in cards])


def compared():
    """The weighted score next to the cost ratio, for suppliers with a grade."""
    chosen, rules, minimum, problems, cards = asked_cards()
    defaults = cost_ratio.DEFAULTS
    costs = cost_ratio.EventCosts(
        number(request.args, "late_line", "Cost of a late line", defaults.late_line, 0, 100_000),
        number(request.args, "bad_invoice", "Cost of a wrong invoice", defaults.bad_invoice,
               0, 100_000),
        number(request.args, "reject_share", "Share lost per rejected unit",
               defaults.reject_share, 0, 10))
    scores = {card.supplier_id: card for card in cards if card.grade != "NR"}
    ratings = [rating for rating in cost_ratio.rate(g.conn, *chosen, problems, costs)
               if rating.supplier_id in scores and rating.spi is not None]
    by_cost = [rating.supplier_id for rating in ratings]
    by_score = [supplier_id for supplier_id in scores if supplier_id in by_cost]
    return {"period": chosen, "costs": costs, "ratings": ratings, "scores": scores,
            "score_ranks": cost_ratio.ranks(by_score), "cost_ranks": cost_ratio.ranks(by_cost),
            "agreement": cost_ratio.rank_agreement(by_score, by_cost),
            "links": {**link_values(chosen, rules), "min_lines": minimum}}


@pages.get("/methods")
def methods():
    return render_template("methods.html", **compared())


@pages.get("/methods.csv")
def export_methods():
    found = compared()
    return csv_file("rating_methods", [
        "supplier_id", "supplier", "purchases_usd", "late_usd", "invoices_usd", "rejects_usd",
        "spi", "spi_rank", "score", "score_rank"], [
        (r.supplier_id, r.name, round(r.purchases, 2), round(r.late_cost, 2),
         round(r.invoice_cost, 2), round(r.reject_cost, 2), round(r.spi, 6),
         found["cost_ranks"][r.supplier_id], round(found["scores"][r.supplier_id].score, 2),
         found["score_ranks"][r.supplier_id]) for r in found["ratings"]])


DELIVERY_NAMES = {"on_time_lines": "On time, by line", "on_time_units": "On time, by units",
                  "in_full": "In full", "otif": "OTIF"}


@pages.get("/delivery")
def deliveries():
    chosen = period(request.args, db.period(g.conn))
    rows = delivery.by_supplier(g.conn, *chosen)
    gaps = sorted(rows, key=lambda row: row.otif - row.on_time_lines)[:CHART_ROWS]
    return render_template(
        "delivery.html", period=chosen, rows=rows, names=DELIVERY_NAMES,
        chart=charts.bars([(row.name, row.on_time_lines - row.otif, None) for row in gaps],
                          lambda share: f"{share * 100:.1f} points"))


@pages.get("/delivery.csv")
def export_deliveries():
    chosen = period(request.args, db.period(g.conn))
    return csv_file("supplier_delivery", ["supplier_id", "supplier", "lines", *DELIVERY_NAMES], [
        (row.supplier_id, row.name, row.lines, *(round(getattr(row, name), 6)
                                                 for name in DELIVERY_NAMES))
        for row in delivery.by_supplier(g.conn, *chosen)])


@pages.get("/<supplier_id>/lines.csv")
def export_lines(supplier_id):
    chosen, _, _, problems, cards = asked_cards()
    if not any(card.supplier_id == supplier_id for card in cards):
        abort(404)
    return csv_file(f"lines_{supplier_id}", [
        "po_line", "item", "service", "promised", "last_delivery", "ordered", "received",
        "rejected", "price_usd", "contract_usd", "billing_problems"], [
        (line.po_line_id, line.item, "no" if line.goods else "yes", line.promised_date,
         line.last_date, line.ordered, line.received, line.rejected, dollars(line.price_cents),
         None if line.contract_cents is None else dollars(line.contract_cents),
         " ".join(line.problems))
        for line in scorecard.due_lines(g.conn, supplier_id, *chosen, problems)])


@pages.get("/<supplier_id>")
def detail(supplier_id):
    chosen, rules, minimum, problems, cards = asked_cards()
    card = next((card for card in cards if card.supplier_id == supplier_id), None)
    if card is None:
        abort(404)
    history = trend.by_supplier(g.conn, *chosen, problems, rules, QUARTER_LINES)
    history = history.get(supplier_id, [])
    measured = next((row for row in delivery.by_supplier(g.conn, *chosen)
                     if row.supplier_id == supplier_id), None)
    lines = scorecard.due_lines(g.conn, supplier_id, *chosen, problems)
    drop = trend.drop(history)
    return render_template(
        "supplier.html", history=history, drop=drop, quarter_lines=QUARTER_LINES,
        actions=review.actions(card, lines, problems, drop), raise_below=review.RAISE_BELOW,
        trend_chart=charts.line([(q.quarter, q.score) for q in history],
                                lambda score: f"{score:.0f}", 0, 100),
        period=chosen, card=card, parts=scorecard.explain(card, rules),
        delivery=measured, delivery_names=DELIVERY_NAMES,
        metric_names=METRIC_NAMES, min_lines=minimum,
        links={**link_values(chosen, rules), "min_lines": minimum}, lines=lines)


saved.add_save_route(pages, GROUP, check_settings)
