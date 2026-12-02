"""How much to order each month when demand is uneven.

The EOQ in landed_cost.py assumes the same demand every day. When a plan says
400 units in March and none in April, other rules do better. All of them pay
order_cost for every order and holding_cost for every unit still in stock at
the end of a period, and none lets stock run out.

    lot for lot     order each period exactly what it needs: no stock, most orders
    fixed EOQ       order the EOQ of the average demand, more than once if needed
    Silver-Meal     cover periods ahead while the cost per period covered falls
    Wagner-Whitin   the cheapest plan of all, found by trying every way to group
                    periods (dynamic programming); the yardstick for the others
"""

import math
from collections import namedtuple

Plan = namedtuple("Plan", "method orders ordering holding total")


def cost(method, orders, demand, order_cost, holding_cost):
    """A Plan from order quantities per period."""
    stock, held = 0, 0
    for ordered, needed in zip(orders, demand):
        stock += ordered - needed
        if stock < 0:
            raise ValueError(f"{method} runs out of stock")
        held += stock
    ordering = order_cost * sum(1 for ordered in orders if ordered)
    return Plan(method, list(orders), ordering, held * holding_cost,
                ordering + held * holding_cost)


def lot_for_lot(demand):
    return list(demand)


def fixed_eoq(demand, order_cost, holding_cost):
    """Whole EOQs, ordered in the period that would otherwise run short."""
    if not holding_cost:  # stock is free: one order for everything
        return [sum(demand)] + [0] * (len(demand) - 1)
    average = sum(demand) / len(demand)
    eoq = max(1, round(math.sqrt(2 * average * order_cost / holding_cost)))
    orders, stock = [], 0
    for needed in demand:
        lots = max(0, math.ceil((needed - stock) / eoq))
        orders.append(lots * eoq)
        stock += lots * eoq - needed
    return orders


def silver_meal(demand, order_cost, holding_cost):
    """From the first period not covered, add periods while the cost per period
    (one order plus holding) keeps falling."""
    orders = [0] * len(demand)
    start = 0
    while start < len(demand):
        if not demand[start]:
            start += 1
            continue
        best_end, best_rate, held = start, order_cost, 0.0
        for end in range(start + 1, len(demand)):
            held += demand[end] * (end - start) * holding_cost
            rate = (order_cost + held) / (end - start + 1)
            if rate > best_rate:
                break
            best_end, best_rate = end, rate
        orders[start] = sum(demand[start:best_end + 1])
        start = best_end + 1
    return orders


def wagner_whitin(demand, order_cost, holding_cost):
    """best[t] is the cheapest cost of covering periods 0..t-1; an order in
    period j covers j..t-1, holding each later period's demand until it is used."""
    periods = len(demand)
    best, choice = [0.0] + [math.inf] * periods, [0] * (periods + 1)
    for end in range(1, periods + 1):
        for start in range(end):
            held = sum(demand[k] * (k - start) for k in range(start, end)) * holding_cost
            ordering = order_cost if any(demand[start:end]) else 0.0
            total = best[start] + ordering + held
            if total < best[end]:
                best[end], choice[end] = total, start
    orders, end = [0] * periods, periods
    while end:
        start = choice[end]
        orders[start] = sum(demand[start:end])
        end = start
    return orders


def months_before(last_day, count=12):
    """The count calendar months up to and including the month of last_day."""
    year, month = int(last_day[:4]), int(last_day[5:7])
    found = []
    for _ in range(count):
        found.append(f"{year:04d}-{month:02d}")
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return found[::-1]


def history(conn, item_id, last_day, count=12):
    """[(month, units ordered)] of an item over the months up to last_day."""
    months = months_before(last_day, count)
    units = dict(conn.execute(
        "SELECT substr(order_date, 1, 7), sum(quantity) FROM po_lines WHERE item_id = ? "
        "AND substr(order_date, 1, 7) BETWEEN ? AND ? GROUP BY 1",
        (item_id, months[0], months[-1])))
    return [(month, units.get(month, 0)) for month in months]


def compare(demand, order_cost, holding_cost):
    """A Plan per method, cheapest first; Wagner-Whitin is never beaten."""
    plans = [
        cost("Lot for lot", lot_for_lot(demand), demand, order_cost, holding_cost),
        cost("Fixed EOQ", fixed_eoq(demand, order_cost, holding_cost), demand, order_cost,
             holding_cost),
        cost("Silver-Meal", silver_meal(demand, order_cost, holding_cost), demand, order_cost,
             holding_cost),
        cost("Wagner-Whitin", wagner_whitin(demand, order_cost, holding_cost), demand,
             order_cost, holding_cost),
    ]
    return sorted(plans, key=lambda plan: plan.total)
