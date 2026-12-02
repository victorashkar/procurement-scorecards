"""How firm is a recommendation? Two questions a buyer asks before signing.

Target price: how far must a losing supplier cut its price to win?
Tipping point: how far can an assumption move before another supplier wins?
"""

from collections import namedtuple

from procurement import landed_cost

Candidate = namedtuple("Candidate", "quote reject_rate")
Tipping = namedtuple("Tipping", "name now change_below winner_below change_above winner_above")


def total(candidate, annual_qty, assume, price_factor=1.0):
    quote = candidate.quote
    if price_factor != 1.0:
        quote = quote._replace(breaks=[(qty, price * price_factor) for qty, price in quote.breaks])
    return landed_cost.best_cost(quote, annual_qty, candidate.reject_rate, assume).total


def target_cut(candidate, annual_qty, target_total, assume=landed_cost.DEFAULTS):
    """The price cut (0.05 = 5%) that brings the landed cost down to the target.

    0.0 if it is there already, None if even free goods would not be enough.
    """
    if total(candidate, annual_qty, assume) <= target_total:
        return 0.0
    if total(candidate, annual_qty, assume, price_factor=0.0) > target_total:
        return None
    # A lower price never raises the cheapest landed cost, so halving works.
    low, high = 0.0, 1.0
    for _ in range(40):
        middle = (low + high) / 2
        if total(candidate, annual_qty, assume, price_factor=middle) > target_total:
            high = middle
        else:
            low = middle
    return 1.0 - low


def winner(candidates, annual_qty, assume):
    """The cheapest quote that can deliver annual_qty, or the cheapest of all if
    none can (then a split award is needed, see split.py)."""
    able = [c for c in candidates if landed_cost.can_supply(c.quote, annual_qty)]
    best = min(able or candidates,
               key=lambda c: (total(c, annual_qty, assume), c.quote.quote_id))
    return best.quote.quote_id


def tipping_points(candidates, annual_qty, assume=landed_cost.DEFAULTS):
    """For each assumption: the nearest value below and above at which another
    quote wins, looking from a quarter to four times the value in 5% steps."""
    now = winner(candidates, annual_qty, assume)

    def volume(value):
        return winner(candidates, max(1, round(value)), assume)

    def rate(name):
        return lambda value: winner(candidates, annual_qty, assume._replace(**{name: value}))

    checks = [("annual quantity", annual_qty, volume)]
    checks += [(name.replace("_", " "), value, rate(name))
               for name, value in assume._asdict().items()]
    points = []
    for name, value, winner_at in checks:
        below = first_change(value, 1 / 1.05, 0.25, winner_at, now)
        above = first_change(value, 1.05, 4.0, winner_at, now)
        points.append(Tipping(name, value, *below, *above))
    return points


def first_change(value, step, limit, winner_at, now):
    """(value, winner) at the first step with another winner, or (None, None)."""
    factor = step
    while limit <= factor <= 1 or 1 <= factor <= limit:
        found = winner_at(value * factor)
        if found != now:
            return value * factor, found
        factor *= step
    return None, None
