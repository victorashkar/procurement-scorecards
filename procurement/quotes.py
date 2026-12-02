"""Compare the quotes for one RFQ and recommend a supplier."""

from collections import namedtuple

from procurement import landed_cost, sensitivity

DEFAULT_REJECT_RATE = 0.01  # used for suppliers without delivery history
BLOCKED_GRADE = "D"

# list_price is the first-tier unit price in USD, the "sticker" price. blocked
# says why the offer may not be chosen, or is "" when it may.
Offer = namedtuple("Offer", "quote_id supplier_id name grade list_price cost blocked")


def compare(conn, rfq_id, cards=(), assume=landed_cost.DEFAULTS, annual_qty=None):
    """Every quote for the RFQ, cheapest landed cost first, blocked ones last.

    cards: scorecards. They supply each supplier's real reject rate. A supplier
    graded D, or one that cannot deliver the whole yearly quantity, is shown but
    not recommended. annual_qty replaces the quantity of the RFQ, to try another
    volume.
    """
    rfq = conn.execute("SELECT * FROM rfqs WHERE rfq_id = ?", (rfq_id,)).fetchone()
    if rfq is None:
        raise ValueError(f"no RFQ called {rfq_id}")
    card_for = {card.supplier_id: card for card in cards}
    names = dict(conn.execute("SELECT supplier_id, name FROM suppliers"))
    offers = []
    annual = annual_qty or rfq["annual_qty"]
    for quote in read_quotes(conn, rfq_id):
        card = card_for.get(quote.supplier_id)
        cost = landed_cost.best_cost(quote, annual, reject_rate(card), assume)
        grade = card.grade if card else "NR"
        offers.append(Offer(
            quote.quote_id, quote.supplier_id, names[quote.supplier_id], grade,
            quote.breaks[0][1] * quote.fx, cost, blocked_because(quote, grade, annual)))
    offers.sort(key=lambda offer: (offer.blocked, offer.cost.total, offer.quote_id))
    return offers


def blocked_because(quote, grade, annual_qty):
    if grade == BLOCKED_GRADE:
        return f"graded {grade}"
    if not landed_cost.can_supply(quote, annual_qty):
        return f"can deliver {quote.capacity:,} of {annual_qty:,} a year"
    return ""


def recommend(offers):
    """The cheapest offer that is not blocked, or None."""
    return next((offer for offer in offers if not offer.blocked), None)


def lowest_list_price(offers):
    """What a buyer who only looks at unit price would choose."""
    allowed = [offer for offer in offers if not offer.blocked]
    return min(allowed, key=lambda offer: (offer.list_price, offer.quote_id), default=None)


PART_NAMES = ("goods", "freight", "duty", "ordering", "holding", "rejects", "terms")


def cost_gap(dearer, cheaper):
    """[(cost part, dollars a year)]: where the first cost is above the second.

    Biggest difference first; the parts add up to the difference of the totals.
    """
    gaps = [(name, getattr(dearer, name) - getattr(cheaper, name)) for name in PART_NAMES]
    return sorted(gaps, key=lambda gap: -abs(gap[1]))


def payment_terms(quote, capital_rate):
    """The terms in the usual short form, and what the buyer does with them."""
    if not quote.discount:
        return f"net {quote.payment_days}"
    terms = f"{quote.discount * 100:g}/{quote.discount_days} net {quote.payment_days}"
    skipping = landed_cost.cost_of_skipping(quote.discount, quote.discount_days,
                                            quote.payment_days)
    rate = "" if skipping is None else f", skipping costs {skipping * 100:.1f}% a year"
    choice = "pay early" if landed_cost.takes_discount(quote, capital_rate) else "pay at net"
    return f"{terms}: {choice}{rate}"


def candidates(conn, rfq_id, offers, cards=()):
    """Quotes whose supplier is not graded D, with their reject rates, for
    sensitivity and split awards. Capacity is left to those, because a split
    can use a supplier that cannot deliver everything alone."""
    rates = {card.supplier_id: reject_rate(card) for card in cards}
    quoted = {quote.quote_id: quote for quote in read_quotes(conn, rfq_id)}
    return [sensitivity.Candidate(quoted[offer.quote_id],
                                  rates.get(offer.supplier_id, DEFAULT_REJECT_RATE))
            for offer in offers if offer.grade != BLOCKED_GRADE]


def reject_rate(card):
    if card is None or card.grade == "NR" or card.metrics["quality"] is None:
        return DEFAULT_REJECT_RATE
    return 1.0 - card.metrics["quality"]


def read_quotes(conn, rfq_id):
    """Quotes for an RFQ. A quote without any price break cannot be compared."""
    quotes = []
    rows = conn.execute(
        "SELECT q.*, f.usd_per_unit FROM quotes q JOIN fx_rates f USING (currency) "
        "WHERE q.rfq_id = ? ORDER BY q.quote_id", (rfq_id,)).fetchall()
    for row in rows:
        breaks = [(from_qty, cents / 100) for from_qty, cents in conn.execute(
            "SELECT from_qty, unit_price_cents FROM price_breaks "
            "WHERE quote_id = ? ORDER BY from_qty", (row["quote_id"],))]
        if not breaks:
            continue
        quotes.append(landed_cost.Quote(
            quote_id=row["quote_id"], supplier_id=row["supplier_id"],
            fx=float(row["usd_per_unit"]), min_qty=row["min_order_qty"],
            multiple=row["order_multiple"],
            freight_order=row["freight_order_cents"] / 100,
            freight_unit=row["freight_unit_cents"] / 100,
            duty_rate=float(row["duty_rate"]), lead_days=row["lead_time_days"],
            payment_days=row["payment_days"], breaks=breaks,
            discount=float(row["discount_rate"]), discount_days=row["discount_days"],
            incoterm=row["incoterm"], capacity=row["capacity"]))
    return quotes
