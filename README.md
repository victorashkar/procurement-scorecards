# procurement-scorecards

A Python and SQLite tool that reads purchase-order, receipt, invoice and quote
CSV files and answers four questions:

1. **Supplier scorecards** - who delivers on time, in full, with good quality, at
   the contract price, with correct bills?
2. **Quote comparison** - which quote is cheapest once freight, duty, currency,
   stock, rejects and payment terms are counted (total landed cost)?
3. **Spend analysis** - where does the money go, by category, supplier, item and
   month, and how much is bought outside existing contracts?
4. **Three-way match** - which invoices do not agree with the order and the delivery?

It uses only the Python standard library (3.9 or newer).

**All data is synthetic.** `procurement/generate.py` makes it from a random seed.
The companies, prices and exchange rates are invented.

## How to run it

```
python -m procurement generate        # write synthetic CSV files to data/
python -m procurement load            # load data/ into procurement.db
python -m procurement report          # write report.md
python -m procurement quotes RFQ001   # compare the quotes for one request
```

Run the tests: `python -m unittest discover -s tests -t .`

Run the benchmark: `python benchmark.py` (under a minute here) or add `--quick`.

`load` makes a new database and will not overwrite an old one; delete
`procurement.db` first. Rows with problems are skipped and printed with the file
name, line number and reason. Add `--help` after any command for its options.

## Example

`python -m procurement quotes RFQ002` on the default synthetic data:

| Supplier | Grade | List price | Order size | Landed/unit | Goods | Freight | Duty | Other | Landed/year |
|---|---|---|---|---|---|---|---|---|---|
| United Manufacturing Inc | B | $24.30 | 500 | $26.97 | $11,665 | $429 | $0 | $1,391 | $13,486 |
| United Trading LLC | C | $24.26 | 500 | $27.36 | $11,644 | $350 | $291 | $1,393 | $13,678 |
| Redwood Industrial Co | C | $22.95 | 500 | $28.58 | $11,016 | $1,481 | $275 | $1,519 | $14,291 |
| Granite Supply Ltd | NR | $27.09 | 500 | $32.14 | $13,002 | $850 | $650 | $1,569 | $16,072 |
| United Industrial Inc | D (blocked) | $20.55 | 500 | $25.28 | $9,862 | $1,031 | $247 | $1,499 | $12,638 |

The cheapest quote is from a supplier graded D, so it is shown but not
recommended. Of the others, Redwood has the lowest list price, but freight moves
it to third place.

## Architecture

```mermaid
flowchart LR
    G[generate.py<br>synthetic CSVs] --> L[loader.py<br>parsing.py<br>check every row]
    L --> D[(SQLite<br>schema.sql)]
    D <--> N[names.py<br>link typed names<br>to suppliers]
    D --> M[matching.py<br>three-way match]
    D --> S[scorecard.py<br>score and grade]
    M -->|billing errors| S
    D --> P[spend.py<br>spend analysis]
    S -->|reject rate, grade| Q[quotes.py<br>landed_cost.py]
    D --> Q
    M --> R[report.py]
    S --> R
    P --> R
    Q --> R
```

| Step | How it works |
|---|---|
| Load | Each column has a parser. Money becomes whole cents. SQLite checks ids and references. |
| Link names | Clean the name (case, punctuation, "Inc", "Mfg"). If that is not equal to a master name, compare spelling with `difflib`. Link only if the best match is at least 0.90 similar and 0.03 ahead of the second; otherwise leave it for a person. |
| Three-way match | Per PO line, compare order price, accepted quantity and invoices. Flags overpricing (over 1%), billing for more than was accepted, duplicates, and bills with no receipt. |
| Scorecard | Five metrics in SQL. Each becomes 0-100 points on a straight line between a "zero" and a "full" value, then a weighted average. A is 85+, B 70+, C 55+, D below. Under 10 lines: not rated. |
| Landed cost | Goods + freight + duty + ordering + stock holding + reject handling - value of paying later, per year. |
| Order size | In each price tier the cost curve is U-shaped with its bottom at the economic order quantity, so only a few sizes need checking. |
| Spend | SQL totals, ABC (80/95%) classes, HHI concentration, and off-contract spend against the cheapest live contract. |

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

Command: `python benchmark.py`. Measured with Python 3.9.6 on Darwin arm64.

### Speed

| PO lines | Load CSV | Link names | 3-way match | Scorecards | Spend | All steps | Lines/s |
|---|---|---|---|---|---|---|---|
| 5,000 | 85 ms | 332 ms | 16 ms | 11 ms | 14 ms | 0.46 s | 10,886 |
| 20,000 | 334 ms | 942 ms | 65 ms | 43 ms | 55 ms | 1.44 s | 13,894 |
| 50,000 | 828 ms | 1,765 ms | 182 ms | 111 ms | 138 ms | 3.04 s | 16,460 |

### Accuracy (5 data sets of 10,000 PO lines)

| Supplier names on PO lines | Lines | Share |
|---|---|---|
| Vendor is in the master list | 48972 | 100% |
| - linked by plain text equality (baseline) | 24366 | 49.8% |
| - linked correctly by this tool | 48764 | 99.6% |
| - left for review | 208 | 0.4% |
| - linked to the wrong supplier | 0 | 0.0% |
| Vendor is not in the master list | 1028 | 100% |
| - linked by mistake | 0 | 0.0% |

| Three-way match | Planted | Flagged | Correct | Precision | Recall |
|---|---|---|---|---|---|
| PRICE | 843 | 779 | 779 | 100.0% | 92.4% |
| QUANTITY | 750 | 750 | 749 | 99.9% | 99.9% |
| DUPLICATE | 746 | 746 | 745 | 99.9% | 99.9% |
| NO_RECEIPT | 732 | 732 | 732 | 100.0% | 100.0% |

### Quotes

| Measure | Result |
|---|---|
| Quotes checked | 1000 |
| Search finds the same cost as trying every order size | 1000 of 1000 |
| Average order sizes tried per quote | 3.2 |
| Search time against trying every size | 182x faster |
| RFQs with a recommendation | 196 |
| RFQs where the lowest list price is not the lowest landed cost | 65 (33.2%) |
| Average extra landed cost of the lowest list price in those RFQs | 7.5% |

How to read this:

- Accuracy is against answer keys that the generator writes and the analysis
  never reads.
- The generator plants the kinds of errors the rules look for, so these numbers
  show that the rules work as designed. They do not predict results on real data.
- PRICE recall is below 100% because some planted overcharges are under the 1%
  tolerance and pass on purpose.
- One planted QUANTITY error was flagged as DUPLICATE and one the other way
  round. Both are split shipments with rejected units where the bills happen to
  fit either explanation. The line is still caught, under the wrong label.
- Of the 200 requests for quotation, 196 get a recommendation. In the other 4
  every supplier that quoted is graded D.
- The landed-cost share and percentage depend on the invented freight and duty
  ranges. They are not a claim about real sourcing.

## Limitations

- Spend is ordered value from POs, in US dollars. Only quotes have currencies.
- Duty is charged on the goods price only. Safety stock, tooling costs and taxes
  are not modelled. Landed cost uses floats and is an estimate, not a ledger.
- On time looks at the last delivery only: a line that arrived 90% on the day and
  10% a day later is late.
- Scorecard weights, the 20% carrying rate and the other cost assumptions are
  judgement calls. They are constants in the code, not taken from a company.
- A typo in the legal suffix ("Summit Trading IInc") is not recognised as a
  suffix, so many of those names go to review.
- Names with the same spelling after cleaning ("Acme Inc", "Acme LLC") are never
  linked automatically.
- The whole quantity goes to one supplier; splitting an award is not supported.
