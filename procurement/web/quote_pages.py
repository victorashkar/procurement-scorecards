"""Quotes: what each offer really costs, who wins and how firmly."""

from flask import Blueprint, abort, g, render_template, request

from procurement import award, db, landed_cost, quotes, scorecard, sensitivity, split
from procurement.web import charts
from procurement.web.export import csv_file
from procurement.web.inputs import number, whole_number

pages = Blueprint("quotes", __name__, url_prefix="/quotes")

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


def asked(rfq):
    base = landed_cost.DEFAULTS
    annual = whole_number(request.args, "annual_qty", "Annual quantity", rfq["annual_qty"],
                          1, 10_000_000)
    assume = landed_cost.Assumptions(
        number(request.args, "order_cost", "Cost per order", base.order_cost, 0, 100_000),
        number(request.args, "carrying_rate", "Carrying rate", base.carrying_rate, 0, 2),
        number(request.args, "capital_rate", "Capital rate", base.capital_rate, 0, 1),
        number(request.args, "reject_cost_share", "Reject handling share",
               base.reject_cost_share, 0, 10))
    weight = number(request.args, "price_weight", "Weight of price", award.PRICE_WEIGHT, 0, 1)
    return annual, assume, weight


def second_share():
    return number(request.args, "second_share", "Share of the second source",
                  split.SECOND_SOURCE_SHARE, 0.05, 0.5)


@pages.get("/<rfq_id>")
def detail(rfq_id):
    rfq = find_rfq(rfq_id)
    annual, assume, weight = asked(rfq)
    scored = cards()
    offers = quotes.compare(g.conn, rfq_id, scored, assume, annual)
    scores = {card.supplier_id: card.score for card in scored if card.grade != "NR"}
    best, cheapest = quotes.recommend(offers), quotes.lowest_list_price(offers)
    quoted = {quote.quote_id: quote for quote in quotes.read_quotes(g.conn, rfq_id)}
    names = {offer.quote_id: offer.name for offer in offers}
    candidates = allowed(offers, quoted, scored)
    share = second_share()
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
        links={"annual_qty": annual, **assume._asdict(), "price_weight": weight,
               "second_share": share},
        chart=charts.stacked_bars(
            [(offer.name, [getattr(offer.cost, part) for part in DRAWN_PARTS])
             for offer in offers], DRAWN_PARTS, lambda dollars: f"${dollars:,.0f}"))


def allowed(offers, quoted, scored):
    """Candidates for firmness and splits: every quote whose supplier is not graded D.

    Capacity is left to the callers, because a split can use a supplier that
    cannot deliver everything alone.
    """
    rates = {card.supplier_id: quotes.reject_rate(card) for card in scored}
    return [sensitivity.Candidate(quoted[offer.quote_id],
                                  rates.get(offer.supplier_id, quotes.DEFAULT_REJECT_RATE))
            for offer in offers if offer.grade != quotes.BLOCKED_GRADE]


def firmness(candidates, offers, annual, assume):
    """({quote: price cut needed to win}, tipping points) for quotes not blocked."""
    able = {offer.quote_id for offer in offers if not offer.blocked}
    candidates = [c for c in candidates if c.quote.quote_id in able]
    target = quotes.recommend(offers).cost.total
    cuts = {c.quote.quote_id: sensitivity.target_cut(c, annual, target, assume)
            for c in candidates}
    return cuts, sensitivity.tipping_points(candidates, annual, assume)


@pages.get("/<rfq_id>.csv")
def export(rfq_id):
    annual, assume, _ = asked(find_rfq(rfq_id))
    offers = quotes.compare(g.conn, rfq_id, cards(), assume, annual)
    return csv_file(f"quotes_{rfq_id}", [
        "quote_id", "supplier", "grade", "blocked", "list_price_usd", "order_qty",
        *(f"{part}_usd" for part in quotes.PART_NAMES), "total_usd", "per_unit_usd"], [
        (offer.quote_id, offer.name, offer.grade, offer.blocked,
         round(offer.list_price, 4), offer.cost.order_qty,
         *(round(getattr(offer.cost, part), 2) for part in quotes.PART_NAMES),
         round(offer.cost.total, 2), round(offer.cost.per_unit, 4)) for offer in offers])
