# How it works

In plain words, in the order the data flows. All data in this repository is synthetic:
`procurement/generate.py` makes it from a random seed, and `docs/example/` was written
by hand. [WORKED_EXAMPLE.md](WORKED_EXAMPLE.md) redoes the main results by hand.

## 1. Load (`parsing.py`, `loader.py`, `workspace.py`)

Each CSV file becomes one table. Every column has a function that checks and converts
its text: money becomes whole cents, dates become year-month-day. A row with a problem
is left out and listed with file, line and reason; it is never repaired by guessing.
The new database is built next to the old one and replaces it only when the whole load
worked.

`checks.py` then looks for rows that loaded but contradict another fact: a delivery,
bill or promised date before the order, a contract that ends before it starts, or a
unit price more than 5 times above or below the item's median (often a price per box
typed as a price per unit). These stay in the data and are listed on the Data page,
because only a person can say which number is wrong.

## 2. Link supplier names (`names.py`)

Buyers type "ACME MFG" and "Acme Manufacturing, Inc.". Both are cleaned (case,
punctuation, legal ending, common abbreviations). If the cleaned name equals exactly one
master name, it is linked. Otherwise the spelling is compared, and the name is linked
only if the closest supplier is at least 0.90 similar and 0.03 ahead of the second.
Anything else waits on the Names page for a person. A wrong link is worse than an open
one, because nobody looks at it again. What a person decides is kept when new files
are loaded, unless the typed name or the chosen supplier is no longer in them.

## 3. Three-way match (`matching.py`)

For each order line: what did we order, what did we accept, what are we billed?

| Problem | Rule | Money at risk |
|---|---|---|
| PRICE | billed price above the order price by more than 1%, or more than $100 above the order on one bill | difference x billed units |
| QUANTITY | more billed than accepted | extra units x order price |
| OVER_ORDER | more accepted and billed than ordered | units above the order x order price |
| DUPLICATE | same invoice number apart from punctuation, or an equal bill when earlier bills already cover all that was accepted | the whole bill |
| NO_RECEIPT | billed, nothing received | the whole bill |

The price check uses two limits because each alone fails somewhere. A 1% share alone
lets $500 through on a $50,000 bill. A $100 limit alone lets a 20% overcharge through
on a $400 bill. Together they hold both. Both limits can be changed on the Invoices
page.

Services (repairs, cleaning) have no goods receipt. An item marked
`receipt_required = no` is matched two ways: its bills are compared with the order
alone, so billing more hours than ordered is a QUANTITY problem and a missing receipt
is not a problem. Its lines count for price and billing on the scorecard, but not for
on time, fill or quality, because nothing is delivered to measure.

A credit note is an invoice with a negative quantity. Suppliers fix a wrong bill in two
ways, and the match follows both: a credit note with the same quantity and price as a
bill cancels that bill, so neither is checked; any other credit note gives back units
and lowers the quantity billed before it is compared with what was accepted.

Two equal bills are normal when an order came in two equal shipments. That is why a
look-alike bill with a new number is a duplicate only when the bills before it already
cover everything accepted. If part of it is still owed (two bills of 5 for 9 accepted
units), only the extra unit is wrong, and it is a QUANTITY problem.

## 4. Rate suppliers

**Weighted points** (`scorecard.py`). Five measures over the lines promised in the
period: on time (a line not delivered is late), quality, fill, price against the
contract, clean bills. Each is turned into 0 to 100 points on a straight line between a
"zero" and a "full" value, then averaged with weights. A measure that does not exist is
left out and the other weights are scaled up. A is 85 or more, B 70, C 55, D below.
Fewer than 10 lines: not rated (NR).

**Cost ratio** (`cost_ratio.py`). SPI = (purchases + cost of mistakes) / purchases. A
late line costs $150, a wrong invoice $60, a rejected unit half its price. These are
inputs on the page.

| | Weighted points | Cost ratio |
|---|---|---|
| Needs | targets and weights | a cost per mistake |
| Right for | regular reviews, the same standard for all | asking if a cheaper supplier is really cheaper |
| Weak point | weights are an opinion | a late small order counts as much as a late big one, so small-order suppliers look bad |

`delivery.py` measures delivery four ways. On time by line is what the scorecard uses.
On time by units gives credit for the part that came on time, which is fairer to a
supplier who ships 90% on the day. In full asks whether the accepted units reached the
order at all. OTIF (on time in full) needs the whole order accepted by the promised
date, so it is never above the other two line measures; a factory that stops when one
part is missing should look at OTIF.

`review.py` turns a scorecard into points to raise at the next supplier review: each
metric under 50 points, every invoice with a match problem, and a falling score, each
with its evidence and a question to ask. Points with a dollar amount come first.

`trend.py` scores each calendar quarter and warns when the latest one with a score is 10
or more points below the one before.

## 5. Compare quotes

**Landed cost** (`landed_cost.py`), per year: goods + freight + duty + ordering +
holding stock + handling rejects - value of paying later. Half an order is in stock on
average, and lead time means more is always under way. The order size is searched in
each price tier around the economic order quantity (EOQ), where ordering and holding
cost balance.

The Incoterm on a quote (Incoterms 2020) says which costs the price already holds.
Under EXW, FCA, FAS and FOB the buyer pays the main carriage, so a quote without freight
is pointed out. Under the C and D rules the seller pays it, so any freight listed is
taken as extra delivery and also pointed out. Under DDP the seller pays import duty
too, so no duty is added to the price and the stock is valued without it.

Payment terms such as "2/10 net 30" offer 2% off for paying within 10 days instead of
30. Skipping the discount means paying 2% to keep 98% of the money 20 days longer:
0.02 / 0.98 x 365 / 20 = 37.2% a year, far above most companies' cost of money. The
landed cost takes whichever is worth more: the discount plus 10 days of money, or 30
days of money at the capital rate.

The EOQ assumes the same demand every day. When demand is uneven by month,
`lot_sizing.py` plans the orders four ways, each paying the cost of an order and, for
every unit still in stock at a month's end, a twelfth of the yearly carrying rate:

| Method | Rule | Right for |
|---|---|---|
| Lot for lot | order each month what it needs | cheap orders, expensive or perishable stock |
| Fixed EOQ | whole EOQs of the average month, when stock would run short | steady demand, fixed pallet sizes |
| Silver-Meal | cover months ahead while the cost per month covered falls | uneven demand with a rule a person can follow |
| Wagner-Whitin | try every way of grouping months (dynamic programming) | the cheapest plan for a known forecast |

Wagner-Whitin is never beaten for the demand it was given; a test checks that on 200
random cases. The page starts from the last twelve months of orders for the item and
lets the buyer type a forecast instead.

**Award** (`award.py`), three ways:

| Method | Chooses | Right for |
|---|---|---|
| Lowest price | lowest list price in US dollars | one-off standard items, delivery included |
| Lowest landed cost | lowest yearly total | repeat purchases with different freight, duty or lead time |
| Best value | highest mix of price points and supplier score | items where a late or bad delivery costs more than its handling |

A supplier graded D is shown but never chosen, and neither is one whose quote says it
can deliver less than the yearly quantity (`capacity`). One without a grade gets the
score 70.

**One supplier or two** (`split.py`). The yearly quantity can be shared between two
suppliers in steps of 5%; each part is costed with its own landed cost at its own
volume. A split is needed when no single quote has the capacity, and chosen when the
buyer wants a second source (by default at least 20%). Splitting usually costs more,
because the smaller volume loses price breaks and pays the fixed cost of each order on
fewer units; the page shows that extra cost, which is the price of the insurance.

| Approach | Right for |
|---|---|
| One supplier | standard items with several able suppliers; lowest cost |
| Two suppliers | critical items (strategic or bottleneck on the Kraljic matrix), or when capacity is short |

**Firmness** (`sensitivity.py`). The price cut a losing supplier would need, found by
halving the interval 40 times, and how far each assumption can move alone before another
quote wins.

## 6. Analyse spend

`spend.py`: totals by category, supplier, item and month. ABC classes: the first 80% of
spend, the next 15%, the rest. HHI adds up squared percentage shares. Off-contract spend
is an item bought elsewhere while a contract for it was live.

`spend_change.py` splits the change between two periods for each item into volume (more
units at the old average price), price (the same supplier charges more or less) and mix
(units moved between suppliers). The parts add up to the change exactly.

`ppv.py` measures purchase price variance: units x (price paid - a standard price),
per item. Above zero means we paid more.

| Standard | Answers | Weak point |
|---|---|---|
| Cheapest live contract for the item | how much buying off contract or above it cost | items without a contract are left out |
| Last year's average price for the item | how much prices moved, whatever the reason | mixes supplier price rises with moves to dearer suppliers; new items are left out |

Against last year, PPV equals the price part plus the mix part of the spend change for
items bought in both years; a test checks this on random data.

`kraljic.py` places each category on a Kraljic matrix. Across: its share of spend.
Up: supply risk, estimated as the average of its concentration (HHI / 10,000) and the
share of its spend with suppliers abroad. A share at or above the average share is high
impact; a risk of 0.5 or more is high. One supplier at home gives exactly 0.5.

| | Low supply risk | High supply risk |
|---|---|---|
| High impact | leverage: tender, use buying power | strategic: partner, plan for failure |
| Low impact | non-critical: simplify buying | bottleneck: secure supply |

ABC looks at spend alone and is right for deciding where to spend analysis time. Kraljic
is right for choosing how to buy a category. Its risk here is only what orders show; a
buyer knows about patents, scarce materials and switching costs that the data does not.

## 7. Show it (`report.py`, `web/`)

The command line prints Markdown. The web app has one module per area in
`procurement/web/`; each reads its inputs (`inputs.py`), calls the functions above and
fills a template. Score weights, quote assumptions and invoice tolerances can be
saved as defaults (`settings.py`, `web/saved.py`); a value is checked by the page
before it is saved, and saved values are kept when new data is loaded. Charts
(`charts.py`) are SVG made on the server, so there is no JavaScript. CSV downloads (`export.py`) put an apostrophe before text that a spreadsheet
would run as a formula.
