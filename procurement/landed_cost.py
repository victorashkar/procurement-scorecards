"""Total landed cost: everything it costs to have a quoted item on the shelf.

The unit price is only the start. Freight, duty, currency, stock holding,
ordering work, rejects and payment terms can change which quote is cheapest.
Estimates are in US dollars per year, as floats (they are not ledger entries).
"""

import math
from collections import namedtuple

# breaks: list of (from_qty, price in the quote's currency), lowest qty first.
# All quote amounts are in the quote's currency; fx turns one unit of it to USD.
# discount: share off the bill when paid within discount_days ("2/10 net 30"
# is discount 0.02, discount_days 10, payment_days 30); 0 when none is offered.
# incoterm: the Incoterms 2020 rule the price is quoted under.
# capacity: the most units a year the supplier can deliver; 0 means no limit.
Quote = namedtuple(
    "Quote",
    "quote_id supplier_id fx min_qty multiple freight_order freight_unit "
    "duty_rate lead_days payment_days breaks discount discount_days incoterm capacity",
    defaults=(0.0, 0, "FCA", 0),
)

# Incoterms 2020 rule -> (main carriage is in the price, import duty is in the price).
# The freight on a quote is always what the buyer pays on top, so under a rule
# with carriage in the price it can only be delivery after the port.
INCOTERMS = {
    "EXW": (False, False), "FCA": (False, False), "FAS": (False, False),
    "FOB": (False, False), "CFR": (True, False), "CIF": (True, False),
    "CPT": (True, False), "CIP": (True, False), "DAP": (True, False),
    "DPU": (True, False), "DDP": (True, True),
}

# Company-wide assumptions. Change them in one place.
Assumptions = namedtuple(
    "Assumptions", "order_cost carrying_rate capital_rate reject_cost_share")
DEFAULTS = Assumptions(
    order_cost=75.0,        # dollars of staff time to place and receive one order
    carrying_rate=0.20,     # yearly cost of holding stock, as a share of its value
    capital_rate=0.08,      # yearly cost of money, for payment terms
    reject_cost_share=0.5,  # handling a rejected unit costs half its price
)

Cost = namedtuple(
    "Cost", "order_qty goods freight duty ordering holding rejects terms total per_unit")


def price_at(quote, order_qty):
    """The unit price for an order this big (all units get the break price)."""
    price = None
    for from_qty, break_price in quote.breaks:
        if order_qty >= from_qty:
            price = break_price
    if price is None:
        raise ValueError(f"{quote.quote_id} has no price for {order_qty} units")
    return price


def cost_at(quote, annual_qty, order_qty, reject_rate=0.0, assume=DEFAULTS):
    """Yearly landed cost when buying annual_qty in orders of order_qty."""
    orders = annual_qty / order_qty
    unit_usd = price_at(quote, order_qty) * quote.fx
    goods = annual_qty * unit_usd
    freight = (orders * quote.freight_order + annual_qty * quote.freight_unit) * quote.fx
    duty = goods * buyer_duty_rate(quote)
    ordering = orders * assume.order_cost
    # Half an order sits in stock on average; more is always on its way to us.
    stock_units = order_qty / 2 + annual_qty * quote.lead_days / 365
    holding = stock_units * unit_usd * (1 + buyer_duty_rate(quote)) * assume.carrying_rate
    rejects = goods * reject_rate * assume.reject_cost_share
    # Paying later is worth money to the buyer, so this one is negative.
    terms = -goods * terms_share(quote, assume.capital_rate)
    total = goods + freight + duty + ordering + holding + rejects + terms
    return Cost(order_qty, goods, freight, duty, ordering, holding, rejects, terms,
                total, total / annual_qty)


def buyer_duty_rate(quote):
    """The duty the buyer pays on top of the price: none under DDP."""
    return 0.0 if INCOTERMS[quote.incoterm][1] else quote.duty_rate


def incoterm_warnings(quote):
    """Where the freight on a quote does not fit its Incoterm."""
    carriage_in_price = INCOTERMS[quote.incoterm][0]
    freight = quote.freight_order or quote.freight_unit
    warnings = []
    if not carriage_in_price and not freight:
        warnings.append(f"under {quote.incoterm} the buyer pays the main carriage, "
                        "but the quote lists no freight")
    if carriage_in_price and freight:
        warnings.append(f"{quote.incoterm} includes the main carriage, so the freight listed "
                        "is counted as extra delivery")
    return warnings


def can_supply(quote, annual_qty):
    return not quote.capacity or annual_qty <= quote.capacity


def terms_share(quote, capital_rate):
    """What the payment terms are worth, as a share of the goods value.

    Paying at the net date keeps the money for payment_days. Taking the discount
    saves the discount and keeps the rest of the money for discount_days. The
    buyer does whichever is worth more.
    """
    pay_late = capital_rate * quote.payment_days / 365
    pay_early = quote.discount + (1 - quote.discount) * capital_rate * quote.discount_days / 365
    return max(pay_late, pay_early) if quote.discount else pay_late


def takes_discount(quote, capital_rate):
    return quote.discount > 0 and terms_share(quote, capital_rate) > (
        capital_rate * quote.payment_days / 365)


def cost_of_skipping(discount, discount_days, payment_days):
    """The yearly interest rate a buyer pays by not taking an early-payment discount.

    Skipping 2/10 net 30 means paying 2% more to keep 98% of the money 20 days
    longer: 0.02 / 0.98 x 365 / 20 = 37.2% a year. None if there are no extra days.
    """
    if payment_days <= discount_days:
        return None
    return discount / (1 - discount) * 365 / (payment_days - discount_days)


def best_cost(quote, annual_qty, reject_rate=0.0, assume=DEFAULTS):
    """The cheapest order size the quote allows, and its landed cost.

    Big orders save freight and reach lower prices but tie money up in stock.
    Inside one price tier the total is U-shaped, with its bottom at the economic
    order quantity (EOQ). So only a few sizes per tier can be the cheapest: the
    allowed sizes just below and above the EOQ, or the ends of the tier.
    """
    costs = [cost_at(quote, annual_qty, qty, reject_rate, assume)
             for qty in candidate_sizes(quote, annual_qty, assume)]
    if not costs:
        raise ValueError(f"{quote.quote_id} has no order size we can buy")
    return min(costs, key=lambda cost: (cost.total, cost.order_qty))


def candidate_sizes(quote, annual_qty, assume=DEFAULTS):
    """Order sizes that could be the cheapest."""
    smallest, largest = size_limits(quote, annual_qty)
    sizes = set()
    for index, (from_qty, price) in enumerate(quote.breaks):
        low = round_up(max(smallest, from_qty), quote.multiple)
        high = largest
        if index + 1 < len(quote.breaks):
            high = min(high, round_down(quote.breaks[index + 1][0] - 1, quote.multiple))
        if low > high:
            continue
        eoq = economic_order_qty(quote, annual_qty, price, assume)
        for size in (round_down(eoq, quote.multiple), round_up(eoq, quote.multiple)):
            sizes.add(min(high, max(low, size)))
    return sorted(sizes)


def size_limits(quote, annual_qty):
    """Smallest and largest order: at most a year of stock, unless the minimum
    order is bigger than that."""
    first_break = quote.breaks[0][0]
    smallest = round_up(max(quote.min_qty, first_break), quote.multiple)
    return smallest, max(smallest, round_down(annual_qty, quote.multiple))


def economic_order_qty(quote, annual_qty, price, assume):
    """The size where cost per order and cost of holding stock balance."""
    per_order = quote.freight_order * quote.fx + assume.order_cost
    hold_one = price * quote.fx * (1 + buyer_duty_rate(quote)) * assume.carrying_rate
    if hold_one == 0:
        return annual_qty
    return math.sqrt(2 * annual_qty * per_order / hold_one)


def round_up(qty, multiple):
    return math.ceil(qty / multiple) * multiple


def round_down(qty, multiple):
    return math.floor(qty / multiple) * multiple
