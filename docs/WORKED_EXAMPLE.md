# Worked example

Synthetic data, written by hand for this page: two suppliers, five order lines, two
quotes. No real company. The files are in `docs/example/`; load them on the Data page
of the web app or with

```
python -m procurement load --data docs/example --db example.db
```

`tests/test_worked_example.py` runs the program on the same files and compares it with
every result below.

## The orders

All lines order 100 brackets. Alpha has a contract at $10.00.

| Line | Supplier | Price | Promised | Last delivery | Received | Rejected | Billed |
|---|---|---|---|---|---|---|---|
| L1 | Alpha | $10.00 | Jan 31 | Jan 30 | 100 | 0 | 100 at $10.00 |
| L2 | Alpha | $10.10 | Feb 28 | Feb 28 | 100 | 2 | 100 at $10.10 |
| L3 | Alpha | $10.10 | Mar 31 | Apr 4 | 100 | 0 | 100 at $10.50 |
| L4 | Alpha | $10.00 | Apr 30 | Apr 29 | 90 | 0 | 90 at $10.00 |
| L5 | Beta | $11.00 | May 30 | May 28 | 100 | 0 | 100 at $11.00, twice (B-1 and B1) |

## Three-way match

- L2: 98 units were accepted, 100 billed. 2 x $10.10 = **$20.20** QUANTITY.
- L3: billed $0.40 above the order, more than the 1% tolerance ($0.101).
  100 x $0.40 = **$40.00** PRICE.
- L4: 90 accepted, 90 billed. No problem; the missing 10 are a fill matter.
- L5: B-1 and B1 are the same number without punctuation. **$1,100.00** DUPLICATE.

## Scorecard of Alpha

Points = 100 x (measured - zero) / (full - zero), kept between 0 and 100.

| Metric | Measured | 0 at | 100 at | Points | Weight | Adds |
|---|---|---|---|---|---|---|
| On time | 3 of 4 lines = 75% | 80% | 98% | 0 | 30% | 0.00 |
| Quality | 388 of 390 units = 99.487% | 95% | 99.9% | 91.58 | 25% | 22.89 |
| Fill | (1 + 1 + 1 + 0.9) / 4 = 97.5% | 90% | 100% | 75 | 15% | 11.25 |
| Price | $4,020 / $4,000 - 1 = 0.5% | 5% | 0% | 90 | 15% | 13.50 |
| Billing | 2 of 4 lines = 50% | 85% | 99% | 0 | 15% | 0.00 |
| **Score** | | | | | | **47.64** |

With 4 lines Alpha is not rated (10 are needed). If 4 lines were enough, 47.64 would be a D.

## Cost ratio (SPI)

| | Purchases | Late line | Wrong invoices | Rejects | SPI |
|---|---|---|---|---|---|
| Alpha | $4,020 | 1 x $150 | 2 x $60 | 2 x $10.10 x 0.5 = $10.10 | 4,300.10 / 4,020 = **1.0697** |
| Beta | $1,100 | - | 1 x $60 | - | 1,160 / 1,100 = **1.0545** |

## Spend

Total $5,120. Alpha has 4,020 / 5,120 = 78.5156%, Beta 21.4844%.
HHI = 78.5156 squared + 21.4844 squared = **6,626**.
L5 was bought from Beta while Alpha's contract was live: off-contract spend $1,100,
which is $1,100 - 100 x $10.00 = **$100.00** above the contract.

## Two quotes for 1,200 brackets a year

Neither supplier is rated, so both get the default reject rate of 1%. Orders come in
multiples of 300. Assumptions: $75 per order, 20% carrying rate, 8% capital rate, half
the price lost per rejected unit.

Alpha quotes $10.00 and $0.50 freight a unit, no lead time. The best order size without
limits is the square root of 2 x 1,200 x 75 / (10 x 0.2) = 300, so 4 orders a year.

Beta quotes 7.20 EUR (x 1.25 = $9.00), freight 60 EUR an order and 0.40 EUR a unit, 5%
duty, 73 days lead time, 73 days to pay. An order costs 60 x 1.25 + 75 = $150 and holding
a unit 9 x 1.05 x 0.2 = $1.89 a year. Square root of 2 x 1,200 x 150 / 1.89 = 436, so 300
or 600 must be checked:

- 300: 4 orders x $150 + (150 + 240) x $1.89 = $1,337.10
- 600: 2 orders x $150 + (300 + 240) x $1.89 = $1,320.60, the cheaper one

The 240 are the units under way: 1,200 x 73 / 365.

| Per year | Alpha, 300 an order | Beta, 600 an order |
|---|---|---|
| Goods | 12,000.00 | 10,800.00 |
| Freight | 1,200 x 0.50 = 600.00 | (2 x 60 + 1,200 x 0.40) x 1.25 = 750.00 |
| Duty | 0.00 | 540.00 |
| Ordering | 4 x 75 = 300.00 | 2 x 75 = 150.00 |
| Holding | 150 x 10 x 0.2 = 300.00 | 540 x 1.89 = 1,020.60 |
| Rejects | 12,000 x 1% x 0.5 = 60.00 | 54.00 |
| Payment terms | 0.00 | -10,800 x 8% x 73 / 365 = -172.80 |
| **Total** | **13,260.00** | **13,141.80** |

Beta's list price is 10% lower, its landed cost only 0.9% lower. Beta wins on lowest
price, on landed cost and on best value (both suppliers have the neutral score).

## What to raise with Alpha

On time (0 points) and billing (0 points) are under 50 points; quality (91.58), fill
(75) and price (90) are not. So two points, the one with money first:

1. Wrong invoices: problems on 2 invoices for 2 lines, $20.20 + $40.00 = **$60.20**.
2. Late deliveries: 1 of 4 lines came after the promised date.

## Delivery four ways (Alpha)

| Line | Last delivery on time | Units in time | Accepted | In full | OTIF |
|---|---|---|---|---|---|
| L1 | yes | 100 | 100 | yes | yes |
| L2 | yes | 100 | 98 | no | no |
| L3 | no (Apr 4) | 0 | 100 | yes | no |
| L4 | yes | 90 | 90 | no | no |

On time by line 3 of 4 = **75%**, by units 290 / 400 = **72.5%**, in full 2 of 4 =
**50%**, OTIF 1 of 4 = **25%**.

## Price variance against the contract

All five lines buy the bracket while Alpha's contract at $10.00 is live, so it is the
standard for every line, Beta's included. Paid $5,120, at standard 500 x $10.00 =
$5,000: PPV **+$120.00**. Against last year there is no standard: nothing was bought
in 2024.

## Kraljic matrix

One category, so Metals has the whole spend and is high impact. Supply risk =
(HHI 6,626 / 10,000 + 0% abroad) / 2 = **0.33**, below 0.5: **leverage**. Tender it.

## What the newer rules would change

These rows are not in the files; `tests/test_worked_example.py` adds them one at a
time to check the result.

- **Credit note.** Alpha sends a credit note of -2 units at $10.10 for L2. Billed is
  now 100 - 2 = 98, the same as accepted: the $20.20 QUANTITY problem disappears.
- **Service.** If the bracket were a service (`receipt_required = no`), the receipts
  would not count: L4 billed 90 of 100 ordered, no problem; L3's late receipt would
  not make Alpha late.
- **Early-payment discount.** Alpha offers 2/10 net 30 on Q1. Paying in 10 days is
  worth 0.02 + 0.98 x 0.08 x 10 / 365 = 2.2148% of the goods, paying at 30 days only
  0.08 x 30 / 365 = 0.6575%, so the buyer pays early. Terms = -12,000 x 2.2148% =
  -$265.78, and Alpha's total falls to **$12,994.22**, below Beta's $13,141.80.
  Skipping the discount would cost 0.02 / 0.98 x 365 / 20 = 37.2% a year.
- **DDP.** Beta quotes the same price delivered duty paid. Duty ($540) goes, and a
  unit in stock is worth $9.00 instead of $9.45, so holding a unit costs $1.80. 600 an
  order is still cheapest: 2 x $150 + 540 x $1.80 = $1,272 against $1,302 for 300.
  Beta's total: 13,141.80 - 540 - 540 x 0.09 = **$12,553.20**.
