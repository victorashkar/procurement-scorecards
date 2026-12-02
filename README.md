# procurement-scorecards

A Python, SQLite and Flask tool that reads purchase-order, receipt, invoice and quote
CSV files and answers four questions:

1. **Supplier scorecards** - who delivers on time, in full, with good quality, at
   the contract price, with correct bills, and what should be raised with them?
2. **Quote comparison** - which quote is cheapest once freight, duty, Incoterm,
   currency, stock, rejects and payment terms are counted (total landed cost), and
   when should the volume be split between two suppliers?
3. **Spend analysis** - where does the money go, why did it change, how far are prices
   from contract and last year, and how much is bought outside existing contracts?
4. **Three-way match** - which invoices, after credit notes, do not agree with the
   order and the delivery (or, for a service, with the order alone)?

**All data is synthetic.** `procurement/generate.py` makes it from a random seed.
The companies, prices and exchange rates are invented.

## Run the web app

Python 3.9 or newer, in a virtual environment if you like:

```
pip install -r requirements.txt
python -m procurement serve
```

Open http://127.0.0.1:8000 and load the synthetic sample, or your own CSV files (the
Data page lists the columns). The app is for one person on one computer: it has no
login and runs on Flask's development server.

| Page | What it shows | What you can change |
|---|---|---|
| Overview | totals, spend per month and category | period |
| Spend | totals with ABC class, concentration, off-contract spend, the lines behind each total, why spend changed, price variance, Kraljic matrix | grouping, periods, standard price |
| Suppliers | scores and grades, how each score was made, points to raise at the next review, score per quarter, comparison with the cost ratio, delivery measured four ways (OTIF) | period, weights, cost per mistake |
| Quotes | landed cost per quote, the winner by three methods, why, how firm it is, the cheapest split between two suppliers, and monthly order plans for uneven demand | volume, cost assumptions, weight of price, second-source share, monthly demand |
| Invoices | three-way match problems and the order, receipts, bills and credit notes behind each | tolerances |
| Names | typed supplier names that need a person, with the closest suppliers | the link |
| Data | loaded and refused rows, rows to check, the columns of each file | the files |

Every table that a decision rests on can be downloaded as CSV, including the names left
for review and the lines behind one supplier's score.

## Run it from the command line

These commands use only the standard library:

```
python -m procurement generate        # write synthetic CSV files to data/
python -m procurement load            # load data/ into procurement.db
python -m procurement report          # write report.md
python -m procurement quotes RFQ001   # compare the quotes for one request
```

`load` will not overwrite an old database; delete `procurement.db` first. Rows with
problems are skipped and printed with the file name, line number and reason; rows that
load but contradict other facts are printed as CHECK lines. Add
`--help` after any command for its options.

Tests: `python -m unittest discover -s tests -t .`

Benchmark: `python benchmark.py` (about a minute here) or add `--quick`.

## Documents

- [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) - every step in plain words
- [docs/WORKED_EXAMPLE.md](docs/WORKED_EXAMPLE.md) - a small case to redo by hand
- [docs/ROADMAP.md](docs/ROADMAP.md) - what is done and what is missing

```mermaid
flowchart LR
    G[generate.py<br>synthetic CSVs] --> L[loader.py<br>parsing.py<br>check every row]
    L --> D[(SQLite<br>schema.sql)]
    D --> C[checks.py<br>rows to check]
    D <--> N[names.py<br>link typed names<br>to suppliers]
    D --> M[matching.py<br>three-way match]
    M -->|billing errors| S[scorecard.py<br>cost_ratio.py<br>delivery.py<br>trend.py<br>review.py]
    D --> S
    D --> P[spend.py<br>spend_change.py<br>ppv.py<br>kraljic.py]
    D --> Q[quotes.py<br>landed_cost.py<br>award.py<br>sensitivity.py<br>split.py<br>lot_sizing.py]
    S -->|reject rate, grade| Q
    M --> W[web/ and report.py]
    S --> W
    P --> W
    Q --> W
```

Scorecard weights and limits are in `RULES` (`scorecard.py`):

| Metric | Weight | 0 points at | 100 points at |
|---|---|---|---|
| On time: due lines whose last delivery met the promised date | 30 | 80% | 98% |
| Quality: received units that passed inspection | 25 | 95% | 99.9% |
| Fill: ordered quantity that arrived | 15 | 90% | 100% |
| Price: amount paid above contract price | 15 | 5% | 0% |
| Billing: billed lines without a three-way match problem | 15 | 85% | 99% |

If a metric cannot be measured (for example, no contract), it is left out and the
other weights are scaled up.

## Benchmark results

Command: `python benchmark.py`. Measured with Python 3.9.6 on Darwin arm64, on
synthetic data.

### Speed

| PO lines | Load CSV | Link names | 3-way match | Scorecards | Spend | All steps | Lines/s |
|---|---|---|---|---|---|---|---|
| 5,000 | 81 ms | 316 ms | 22 ms | 11 ms | 13 ms | 0.44 s | 11,286 |
| 20,000 | 316 ms | 926 ms | 91 ms | 42 ms | 52 ms | 1.43 s | 13,973 |
| 50,000 | 791 ms | 1,786 ms | 245 ms | 108 ms | 132 ms | 3.08 s | 16,256 |

### Accuracy (5 data sets of 10,000 PO lines)

| Supplier names on PO lines | Lines | Share |
|---|---|---|
| Vendor is in the master list | 48998 | 100% |
| - linked by plain text equality (baseline) | 24526 | 50.1% |
| - linked correctly by this tool | 48803 | 99.6% |
| - left for review | 195 | 0.4% |
| - linked to the wrong supplier | 0 | 0.0% |
| Vendor is not in the master list | 1002 | 100% |
| - linked by mistake | 0 | 0.0% |

| Three-way match | Planted | Flagged | Correct | Precision | Recall |
|---|---|---|---|---|---|
| PRICE | 454 | 430 | 430 | 100.0% | 94.7% |
| QUANTITY | 461 | 462 | 461 | 99.8% | 100.0% |
| OVER_ORDER | 443 | 410 | 410 | 100.0% | 92.6% |
| DUPLICATE | 607 | 606 | 606 | 100.0% | 99.8% |
| NO_RECEIPT | 516 | 516 | 516 | 100.0% | 100.0% |

### Quotes

| Measure | Result |
|---|---|
| Quotes checked | 1125 |
| Search finds the same cost as trying every order size | 1125 of 1125 |
| Average order sizes tried per quote | 3.2 |
| Search time against trying every size | 179x faster |
| RFQs with a recommendation | 221 |
| RFQs where the lowest list price is not the lowest landed cost | 57 (25.8%) |
| Average extra landed cost of the lowest list price in those RFQs | 5.1% |

### Methods

| Measure | Result |
|---|---|
| Rank agreement of weighted points and cost ratio (lowest to highest seed) | 0.47 to 0.75 |
| RFQs with an award | 221 |
| Lowest price and lowest landed cost choose another quote | 57 (25.8%) |
| Lowest landed cost and best value choose another quote | 80 (36.2%) |
| RFQs that need two suppliers because of capacity | 19 |
| Extra yearly cost of a second source of at least 20% (median, lowest to highest) | 3.4% (0.0% to 31.1%) |

How to read this:

- Accuracy is against answer keys that the generator writes and the analysis
  never reads.
- The generator plants the kinds of errors the rules look for, so these numbers
  show that the rules work as designed. They do not predict results on real data.
- PRICE recall is below 100% because some planted overcharges are under both the 1%
  and the $100 limit and pass on purpose. All 24 that were not flagged are of that
  kind.
- OVER_ORDER recall is below 100% because a rejected or missing part of the delivery
  can bring the accepted total back to the ordered quantity or below. All 33 lines
  that were not flagged are of that kind.
- One line has two bills of 5 for 9 accepted units and then a bill of 4. Without a
  repeated invoice number the data cannot say which bill is the repeat; the line is
  flagged as QUANTITY instead of DUPLICATE, with the same 5 units at risk.
- A quarter of the planted PRICE and QUANTITY errors are put right by a credit note
  before payment and are not in the answer key. Precision of 100% means none of them
  was flagged.
- Of the 225 requests for quotation, 221 get a single-supplier recommendation. In one
  every supplier that quoted is graded D; in the other three the suppliers not graded
  D lack the capacity alone, and one of those three can be covered by a split.
- One quote in five is generated with a capacity below the yearly quantity, so the 19
  RFQs that need two suppliers follow from that choice, not from any market.
- The landed-cost share and percentage depend on the invented freight and duty
  ranges. They are not a claim about real sourcing.

## Limitations

- Spend is ordered value from POs, in US dollars. Only quotes have currencies, at one
  fixed rate each.
- Duty is charged on the goods price only (the US way); countries that charge it on
  goods plus freight (CIF value) are not modelled. Safety stock, tooling costs and taxes
  are not modelled. The Incoterm decides only whether duty is added and which freight
  looks wrong; insurance under CIF and CIP is not counted.
- The scorecard's on time looks at the last delivery only: a line that arrived 90% on
  the day and 10% a day later is late. The Delivery page shows the measure by units.
- Returns after acceptance are not handled. A credit note must name the PO line it
  corrects. A service is checked against the order only, so work billed but never done
  is not caught.
- Scorecard weights, the cost per mistake, the 20% carrying rate and the other
  assumptions are judgement calls, not taken from a company. The web app lets you
  change them. Weights, quote assumptions and invoice tolerances can be saved as
  defaults (one set, not one per user); the costs per mistake cannot.
- A typo in the legal suffix ("Summit Trading IInc") is not recognised as a
  suffix, so many of those names go to review.
- Names with the same spelling after cleaning ("Acme Inc", "Acme LLC") are never
  linked automatically.
- A new load replaces all data. Names decided by hand are carried over when the typed
  name and the chosen supplier are still in the new files; the others are dropped.
- A split award uses at most two suppliers, in steps of 5%. The risk a second source
  removes is not priced; the page shows only what it costs.
