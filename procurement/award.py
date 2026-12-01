"""Three ways to choose among the quotes of one RFQ.

Lowest price looks at the first-tier unit price. Lowest landed cost adds
freight, duty, stock and the rest. Best value also counts how the supplier has
performed, using the proportional rule common in tenders:

    price points = 100 x cheapest landed cost / this landed cost
    value        = weight x price points + (1 - weight) x supplier score

None of them may choose a blocked (grade D) supplier.
"""

from collections import namedtuple

from procurement import quotes

PRICE_WEIGHT = 0.6
# A supplier without a grade gets the lowest score of a B: not punished for
# being new, not ahead of a proven one either.
UNRATED_SCORE = 70.0

Value = namedtuple("Value", "offer price_points supplier_score total")
Award = namedtuple("Award", "method offer reason")


def best_value(offers, scores, price_weight=PRICE_WEIGHT):
    """Values of all offers that are not blocked, best first.

    scores: {supplier_id: scorecard score} of rated suppliers.
    """
    allowed = [offer for offer in offers if not offer.blocked]
    if not allowed:
        return []
    cheapest = min(offer.cost.total for offer in allowed)
    values = []
    for offer in allowed:
        points = 100 * cheapest / offer.cost.total if offer.cost.total > 0 else 100.0
        score = scores.get(offer.supplier_id, UNRATED_SCORE)
        values.append(Value(offer, points, score,
                            price_weight * points + (1 - price_weight) * score))
    return sorted(values, key=lambda v: (-v.total, v.offer.cost.total, v.offer.quote_id))


def compare(offers, scores, price_weight=PRICE_WEIGHT):
    """The choice of each method, or an empty list when every supplier is blocked."""
    values = best_value(offers, scores, price_weight)
    if not values:
        return []
    price, landed, value = (quotes.lowest_list_price(offers), quotes.recommend(offers), values[0])
    return [
        Award("Lowest price", price, f"list price ${price.list_price:,.2f}"),
        Award("Lowest landed cost", landed, f"${landed.cost.total:,.0f} a year landed"),
        Award("Best value", value.offer,
              f"{value.price_points:.1f} price points and supplier score "
              f"{value.supplier_score:.1f} make {value.total:.1f}"),
    ]
