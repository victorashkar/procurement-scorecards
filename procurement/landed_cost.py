"""Total landed cost: everything it costs to have a quoted item on the shelf.

The unit price is only the start. Freight, duty, currency, stock holding,
ordering work, rejects and payment terms can change which quote is cheapest.
Estimates are in US dollars per year, as floats (they are not ledger entries).
"""

from collections import namedtuple

# breaks: list of (from_qty, price in the quote's currency), lowest qty first.
# All quote amounts are in the quote's currency; fx turns one unit of it to USD.
Quote = namedtuple(
    "Quote",
    "quote_id supplier_id fx min_qty multiple freight_order freight_unit "
    "duty_rate lead_days payment_days breaks",
)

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
    duty = goods * quote.duty_rate
    ordering = orders * assume.order_cost
    # Half an order sits in stock on average; more is always on its way to us.
    stock_units = order_qty / 2 + annual_qty * quote.lead_days / 365
    holding = stock_units * unit_usd * (1 + quote.duty_rate) * assume.carrying_rate
    rejects = goods * reject_rate * assume.reject_cost_share
    # Paying later is worth money to the buyer, so this one is negative.
    terms = -goods * assume.capital_rate * quote.payment_days / 365
    total = goods + freight + duty + ordering + holding + rejects + terms
    return Cost(order_qty, goods, freight, duty, ordering, holding, rejects, terms,
                total, total / annual_qty)
