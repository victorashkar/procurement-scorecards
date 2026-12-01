# Roadmap

What a buyer or purchasing analyst would still need from this tool, most needed
first. Finished items are ticked and stay in the list.

## 1. Use it without a command line

- [ ] Web app that starts in two commands and loads sample data or CSV files
- [ ] Overview, spend, supplier, quote and invoice pages with charts
- [ ] Every result can be opened to see the rows and the arithmetic behind it
- [ ] CSV export of every table
- [ ] Clear messages for no data, wrong files and wrong input
- [ ] A person can decide the supplier names the matcher left open

## 2. Correct in the cases that happen in practice

- [x] ABC classes decided in whole cents, so a group exactly at 80% is not a rounding accident
- [x] Two suppliers or items with the same name are not added together
- [x] Deliveries and bills above the ordered quantity (over-shipment)
- [ ] The scorecard charges overdue lines that never arrived
- [ ] Credit notes (negative invoices) and returns
- [ ] Orders for services, which have no receipt (two-way match)
- [ ] Tolerance as a percentage and a dollar limit together
- [ ] Incoterms: which freight and duty the quote already includes
- [ ] Duty on the customs value (goods plus freight where the country uses CIF)
- [ ] Contracts with a minimum volume or price tiers

## 3. More than one method

- [ ] Supplier rating: weighted points next to the cost-ratio method (SPI)
- [ ] Award: lowest price, lowest landed cost, and best value with the score counted
- [ ] Spend change split into price, volume and mix
- [ ] Purchase price variance against contract and against last year
- [ ] Kraljic matrix: spend against supply risk
- [ ] Split award between two suppliers, with capacity limits
- [ ] Order size: yearly EOQ next to lot sizing for uneven demand
- [ ] Early-payment discounts and what it costs to skip them

## 4. Checkable

- [ ] Worked example that can be redone by hand, and a test that keeps it true
- [ ] HOW_IT_WORKS in plain words
- [ ] Sensitivity: how far an assumption must move before the recommendation changes
- [ ] Benchmark of the name matcher on harder spellings, with the cost of each wrong link
- [ ] Trend per supplier per quarter, with a warning when a grade falls

## 5. Everyday use

- [ ] Saved assumptions and score weights
- [ ] Action list per supplier (what to raise at the next review)
- [ ] Data checks before load (dates out of order, price far from the usual one)
- [ ] Load more data into an existing database instead of replacing it
