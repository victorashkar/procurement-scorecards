"""Split an award between two suppliers.

Buyers split for two reasons: no single supplier can deliver the whole yearly
quantity (capacity), or they want a second source in case the first one fails.
Splitting has a price: each supplier gets a smaller volume, so price breaks
are lost and fixed costs per order are spread over fewer units.

Shares are tried in steps of 5%. Each part is costed on its own with the
landed cost of that quote at that yearly quantity.
"""

from collections import namedtuple
from itertools import combinations

from procurement import landed_cost

STEP = 0.05
SECOND_SOURCE_SHARE = 0.2  # a common floor for the smaller supplier

Part = namedtuple("Part", "quote_id qty cost")
Plan = namedtuple("Plan", "parts total")


def plans(candidates, annual_qty, assume=landed_cost.DEFAULTS, min_share=0.0, step=STEP):
    """Every allowed plan, cheapest first.

    candidates: sensitivity.Candidate (quote and reject rate) of the suppliers
    that may be chosen. With min_share above 0 only two-supplier plans are
    made, and the smaller part gets at least that share.
    """
    def part(candidate, qty):
        cost = landed_cost.best_cost(candidate.quote, qty, candidate.reject_rate, assume)
        return Part(candidate.quote.quote_id, qty, cost)

    found = []
    if not min_share:
        found += [[part(c, annual_qty)] for c in candidates
                  if landed_cost.can_supply(c.quote, annual_qty)]
    steps = round(1 / step)
    for first, second in combinations(candidates, 2):
        for k in range(1, steps):
            qty = round(annual_qty * k / steps)
            rest = annual_qty - qty
            if min(qty, rest) < min_share * annual_qty or not qty or not rest:
                continue
            if not (landed_cost.can_supply(first.quote, qty)
                    and landed_cost.can_supply(second.quote, rest)):
                continue
            found.append([part(first, qty), part(second, rest)])
    priced = [Plan(parts, sum(p.cost.total for p in parts)) for parts in found]
    return sorted(priced, key=lambda plan: (plan.total, [p.quote_id for p in plan.parts]))


def best(candidates, annual_qty, assume=landed_cost.DEFAULTS, min_share=0.0, step=STEP):
    """The cheapest plan, or None when even two suppliers together cannot deliver."""
    return next(iter(plans(candidates, annual_qty, assume, min_share, step)), None)
