# Roadmap

What a buyer or purchasing analyst would still need from this tool, most needed
first. Finished items are ticked and stay in the list.

Next, in this order: returns after acceptance (they touch every delivery measure,
because a return must not count as the last delivery), contracts with volume tiers
(PPV and off-contract spend use one contract price today), duty on CIF value, and a
supply risk a person can correct, since the Kraljic estimate only sees orders.

## 1. Use it without a command line

- [x] Web app that starts in two commands and loads sample data or CSV files
- [x] Overview, spend, supplier, quote and invoice pages with charts
- [x] Every result can be opened to see the rows and the arithmetic behind it
- [x] CSV export of spend, scorecards, quotes and invoice problems
- [x] CSV export of the name review, the method comparison and the lines of one supplier
- [x] Clear messages for no data, wrong files and wrong input
- [x] A person can decide the supplier names the matcher left open

## 2. Correct in the cases that happen in practice

- [x] ABC classes decided in whole cents, so a group exactly at 80% is not a rounding accident
- [x] Two suppliers or items with the same name are not added together
- [x] Deliveries and bills above the ordered quantity (over-shipment)
- [x] The scorecard charges overdue lines that never arrived
- [x] Credit notes (negative invoices)
- [ ] Returns to the supplier after acceptance
- [x] Orders for services, which have no receipt (two-way match)
- [x] Tolerance as a percentage and a dollar limit together
- [x] Incoterms: which freight and duty the quote already includes
- [ ] Duty on the customs value (goods plus freight where the country uses CIF)
- [ ] Contracts with a minimum volume or price tiers
- [ ] Exchange rates by date, not one fixed rate per currency
- [ ] Tolerances per supplier or category

## 3. More than one method

- [x] Supplier rating: weighted points next to the cost-ratio method (SPI)
- [x] Award: lowest price, lowest landed cost, and best value with the score counted
- [x] Spend change split into price, volume and mix
- [x] Purchase price variance against contract and against last year
- [x] Kraljic matrix: spend against supply risk
- [ ] Supply risk that a person can correct per category
- [x] Split award between two suppliers, with capacity limits
- [ ] Price the risk a second source removes (chance and cost of a supplier failing)
- [x] Order size: yearly EOQ next to lot sizing for uneven demand
- [ ] A demand forecast for lot sizing instead of last year's orders
- [x] On time by line, by units and in full (OTIF), and when each is right
- [x] Early-payment discounts and what it costs to skip them

## 4. Checkable

- [x] Worked example that can be redone by hand, and a test that keeps it true
- [x] HOW_IT_WORKS in plain words
- [x] Sensitivity: how far an assumption must move before the recommendation changes
- [ ] Benchmark of the name matcher on harder spellings, with the cost of each wrong link
- [x] Trend per supplier per quarter, with a warning when a grade falls

## 5. Everyday use

- [x] Keep hand-made name decisions when new data is loaded
- [x] Saved assumptions and score weights
- [x] Action list per supplier (what to raise at the next review)
- [x] Data checks after load (dates out of order, price far from the usual one)
- [ ] Load more data into an existing database instead of replacing it
