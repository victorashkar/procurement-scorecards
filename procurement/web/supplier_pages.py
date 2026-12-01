"""Supplier scorecards, and why each supplier got its score."""

from flask import Blueprint, abort, g, render_template, request

from procurement import db, matching, scorecard
from procurement.web import charts
from procurement.web.export import csv_file
from procurement.web.inputs import InputError, period, whole_number

pages = Blueprint("suppliers", __name__, url_prefix="/suppliers")

METRIC_NAMES = {"on_time": "On time", "quality": "Quality", "fill": "Fill",
                "price": "Over contract", "billing": "Clean bills"}


def asked_rules():
    weights = {name: whole_number(request.args, f"weight_{name}", f"Weight of {label}",
                                  scorecard.RULES[name][0], 0, 100)
               for name, label in METRIC_NAMES.items()}
    if not any(weights.values()):
        raise InputError("At least one weight must be above 0.")
    return scorecard.with_weights(weights)


def link_values(chosen, rules):
    """The settings of this page, to carry over to the next one."""
    return {"start": chosen.start, "end": chosen.end,
            **{f"weight_{name}": rule[0] for name, rule in rules.items()}}


def asked_cards():
    chosen, rules = period(request.args, db.period(g.conn)), asked_rules()
    minimum = whole_number(request.args, "min_lines", "Lines needed for a grade",
                           scorecard.MIN_LINES, 1, 1000)
    problems = matching.match_all(g.conn)
    cards = scorecard.build(g.conn, *chosen, problems, rules, minimum)
    return chosen, rules, minimum, problems, cards


@pages.get("/")
def show():
    chosen, rules, minimum, _, cards = asked_cards()
    grades = [(grade, sum(card.grade == grade for card in cards)) for grade in "ABCD"]
    return render_template(
        "suppliers.html", period=chosen, rules=rules, min_lines=minimum, cards=cards,
        metric_names=METRIC_NAMES, links={**link_values(chosen, rules), "min_lines": minimum},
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


@pages.get("/<supplier_id>")
def detail(supplier_id):
    chosen, rules, minimum, problems, cards = asked_cards()
    card = next((card for card in cards if card.supplier_id == supplier_id), None)
    if card is None:
        abort(404)
    return render_template(
        "supplier.html", period=chosen, card=card, parts=scorecard.explain(card, rules),
        metric_names=METRIC_NAMES, min_lines=minimum,
        links={**link_values(chosen, rules), "min_lines": minimum},
        lines=scorecard.due_lines(g.conn, supplier_id, *chosen, problems))
