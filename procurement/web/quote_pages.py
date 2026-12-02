"""Quotes: what each offer really costs, who wins and how firmly."""

from flask import Blueprint, abort, g, render_template, request

from procurement import (
    award,
    db,
    landed_cost,
    lot_sizing,
    quotes,
    scorecard,
    sensitivity,
    split,
)
from procurement.web import charts, saved
from procurement.web.export import csv_file
from procurement.web.inputs import InputError, number, whole_number

pages = Blueprint("quotes", __name__, url_prefix="/quotes")

GROUP = "quotes"
# Payment terms lower the cost, so they cannot be a part of a bar.
DRAWN_PARTS = quotes.PART_NAMES[:-1]


def cards():
    return scorecard.build(g.conn, *db.period(g.conn))


@pages.get("/")
def show():
    scored = cards()
    rows = []
    for rfq in g.conn.execute("SELECT r.rfq_id, i.description, r.annual_qty FROM rfqs r "
                              "JOIN items i USING (item_id) ORDER BY 1").fetchall():
        offers = quotes.compare(g.conn, rfq["rfq_id"], scored)
        rows.append((rfq, len(offers), quotes.recommend(offers),
                     quotes.lowest_list_price(offers)))
    return render_template("rfqs.html", rows=rows)


def find_rfq(rfq_id):
    rfq = g.conn.execute("SELECT r.*, i.description FROM rfqs r JOIN items i USING (item_id) "
                         "WHERE rfq_id = ?", (rfq_id,)).fetchone()
    if rfq is None:
        abort(404)
    return rfq


def assumptions(values):
    base = landed_cost.DEFAULTS
    return landed_cost.Assumptions(
        number(values, "order_cost", "Cost per order", base.order_cost, 0, 100_000),
        number(values, "carrying_rate", "Carrying rate", base.carrying_rate, 0, 2),
        number(values, "capital_rate", "Capital rate", base.capital_rate, 0, 1),
        number(values, "reject_cost_share", "Reject handling share",
               base.reject_cost_share, 0, 10))


def price_weight(values):
    return number(values, "price_weight", "Weight of price", award.PRICE_WEIGHT, 0, 1)


def second_share(values):
    return number(values, "second_share", "Share of the second source",
                  split.SECOND_SOURCE_SHARE, 0.05, 0.5)


def check_settings(values):
    assumptions(values)
    price_weight(values)
    second_share(values)


def asked(rfq):
    """(yearly quantity, assumptions, weight of price, share of a second source)."""
    values = saved.values(GROUP)
    annual = whole_number(values, "annual_qty", "Annual quantity", rfq["annual_qty"],
                          1, 10_000_000)
    return annual, assumptions(values), price_weight(values), second_share(values)


@pages.get("/<rfq_id>")
def detail(rfq_id):
    rfq = find_rfq(rfq_id)
    annual, assume, weight, share = asked(rfq)
    scored = cards()
    offers = quotes.compare(g.conn, rfq_id, scored, assume, annual)
    scores = {card.supplier_id: card.score for card in scored if card.grade != "NR"}
    best, cheapest = quotes.recommend(offers), quotes.lowest_list_price(offers)
    quoted = {quote.quote_id: quote for quote in quotes.read_quotes(g.conn, rfq_id)}
    names = {offer.quote_id: offer.name for offer in offers}
    candidates = quotes.candidates(g.conn, rfq_id, offers, scored)
    links = {"annual_qty": annual, **assume._asdict(), "price_weight": weight,
             "second_share": share}
    return render_template(
        "rfq.html", rfq=rfq, annual=annual, assume=assume, price_weight=weight, offers=offers,
        best=best, cheapest=cheapest, names=names,
        quoted=quoted, payment_terms=quotes.payment_terms,
        warnings=[(names[quote_id], text) for quote_id, quote in quoted.items()
                  for text in landed_cost.incoterm_warnings(quote)],
        gap=quotes.cost_gap(cheapest.cost, best.cost) if best else [],
        values=award.best_value(offers, scores, weight),
        awards=award.compare(offers, scores, weight),
        firmness=firmness(candidates, offers, annual, assume) if best else None,
        cheapest_plan=split.best(candidates, annual, assume), second_share=share,
        dual_plan=split.best(candidates, annual, assume, min_share=share),
        links=links, savable=saved.pick(GROUP, links),
        chart=charts.stacked_bars(
            [(offer.name, [getattr(offer.cost, part) for part in DRAWN_PARTS])
             for offer in offers], DRAWN_PARTS, lambda dollars: f"${dollars:,.0f}"))


def firmness(candidates, offers, annual, assume):
    """({quote: price cut needed to win}, tipping points) for quotes not blocked."""
    able = {offer.quote_id for offer in offers if not offer.blocked}
    candidates = [c for c in candidates if c.quote.quote_id in able]
    target = quotes.recommend(offers).cost.total
    cuts = {c.quote.quote_id: sensitivity.target_cut(c, annual, target, assume)
            for c in candidates}
    return cuts, sensitivity.tipping_points(candidates, annual, assume)


@pages.get("/<rfq_id>/lots")
def lots(rfq_id):
    """Order plans for the last year's monthly demand, bought from the winner, or
    from the cheapest supplier not graded D when capacity leaves no winner."""
    rfq = find_rfq(rfq_id)
    assume = asked(rfq)[1]
    offers = quotes.compare(g.conn, rfq_id, cards(), assume)
    best = quotes.recommend(offers) or next(
        (offer for offer in offers if offer.grade != quotes.BLOCKED_GRADE), None)
    if best is None:
        return render_template("message.html", title="No order plan",
                               text="Every supplier that quoted is graded D, so there is no "
                                    "price or freight to plan orders with.")
    quote = next(q for q in quotes.read_quotes(g.conn, rfq_id) if q.quote_id == best.quote_id)
    months = lot_sizing.history(g.conn, rfq["item_id"], db.last_order(g.conn))
    demand = asked_demand([units for _, units in months])
    order_cost = assume.order_cost + quote.freight_order * quote.fx
    unit_usd = best.cost.goods / rfq["annual_qty"]  # at the order size of the landed cost
    holding_cost = (unit_usd * (1 + landed_cost.buyer_duty_rate(quote))
                    * assume.carrying_rate / 12)
    plans = lot_sizing.compare(demand, order_cost, holding_cost) if any(demand) else []
    return render_template(
        "lots.html", rfq=rfq, best=best, months=[month for month, _ in months], demand=demand,
        order_cost=order_cost, holding_cost=holding_cost, plans=plans, assume=assume,
        links={**assume._asdict()})


def asked_demand(history):
    """Twelve monthly quantities typed with commas, or the history."""
    text = request.args.get("demand", "").strip()
    if not text:
        return history
    try:
        demand = [int(part.replace(" ", "")) for part in text.split(",")]
    except ValueError:
        raise InputError(f"Demand must be 12 whole numbers with commas between, not {text!r}."
                         ) from None
    if len(demand) != 12 or min(demand) < 0:
        raise InputError("Demand must be 12 whole numbers of 0 or more, one a month.")
    return demand


@pages.get("/<rfq_id>.csv")
def export(rfq_id):
    annual, assume, _, _ = asked(find_rfq(rfq_id))
    offers = quotes.compare(g.conn, rfq_id, cards(), assume, annual)
    return csv_file(f"quotes_{rfq_id}", [
        "quote_id", "supplier", "grade", "blocked", "list_price_usd", "order_qty",
        *(f"{part}_usd" for part in quotes.PART_NAMES), "total_usd", "per_unit_usd"], [
        (offer.quote_id, offer.name, offer.grade, offer.blocked,
         round(offer.list_price, 4), offer.cost.order_qty,
         *(round(getattr(offer.cost, part), 2) for part in quotes.PART_NAMES),
         round(offer.cost.total, 2), round(offer.cost.per_unit, 4)) for offer in offers])


saved.add_save_route(pages, GROUP, check_settings)
