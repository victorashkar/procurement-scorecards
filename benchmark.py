"""Measure speed and accuracy on synthetic data.

    python benchmark.py           full run
    python benchmark.py --quick   small run for CI

Accuracy compares the analysis with the generator's answer keys.
"""

import argparse
import platform
import statistics
import tempfile
import time

from procurement import (
    award,
    cost_ratio,
    db,
    landed_cost,
    loader,
    matching,
    names,
    quotes,
    scorecard,
    spend,
    split,
)
from procurement.generate import Generator, write_csvs
from procurement.report import percent, table

PERIOD = ("2024-01-01", "2025-12-31")


def timed(function, *args):
    start = time.perf_counter()
    result = function(*args)
    return result, time.perf_counter() - start


def run_once(lines, seed):
    """Run the whole pipeline. Returns (conn, tables, problems, {step: seconds})."""
    tables = Generator(lines, seed=seed).build()
    conn = db.create()
    seconds = {}
    with tempfile.TemporaryDirectory() as folder:
        write_csvs(tables, folder)
        (_, rejected), seconds["load"] = timed(loader.load_folder, conn, folder)
    assert not rejected, rejected[:3]
    _, seconds["names"] = timed(names.link_po_lines, conn)
    problems, seconds["match"] = timed(matching.match_all, conn)
    _, seconds["scorecards"] = timed(scorecard.build, conn, *PERIOD, problems)
    _, seconds["spend"] = timed(all_spend_reports, conn)
    return conn, tables, problems, seconds


def all_spend_reports(conn):
    for dimension in spend.GROUP_BY:
        spend.by(conn, dimension, *PERIOD)
    spend.concentration(conn, *PERIOD)
    spend.off_contract(conn, *PERIOD)


def speed(sizes):
    rows = []
    for lines in sizes:
        # Best of three, to keep other programs on the machine out of the numbers.
        runs = [run_once(lines, seed=7)[3] for _ in range(3)]
        best = {step: min(run[step] for run in runs) for step in runs[0]}
        whole = min(sum(run.values()) for run in runs)
        rows.append([f"{lines:,}", *(f"{s * 1000:,.0f} ms" for s in best.values()),
                     f"{whole:.2f} s", f"{lines / whole:,.0f}"])
    print("## Speed\n\n" + table(["PO lines", "Load CSV", "Link names", "3-way match",
                                  "Scorecards", "Spend", "All steps", "Lines/s"], rows) + "\n")


def name_counts(conn, tables):
    """Compare linked suppliers with the truth, next to plain text equality."""
    counts = dict.fromkeys(["known", "right", "wrong", "review", "plain", "unknown",
                            "unknown_linked"], 0)
    typed_is = {row["name"]: row["supplier_id"] for row in tables["suppliers"]}
    linked = conn.execute("SELECT po_line_id, supplier_id, supplier_name FROM po_lines")
    truth = {row["po_line_id"]: row["supplier_id"] for row in tables["true_suppliers"]}
    for line, found, typed in linked:
        if not truth[line]:
            counts["unknown"] += 1
            counts["unknown_linked"] += found is not None
            continue
        counts["known"] += 1
        counts["right"] += found == truth[line]
        counts["review"] += found is None
        counts["wrong"] += found not in (None, truth[line])
        counts["plain"] += typed_is.get(typed) == truth[line]
    return counts


def match_counts(tables, problems):
    """{kind: (planted, flagged, both)} counted per PO line."""
    planted = {(row["po_line_id"], row["kind"]) for row in tables["true_exceptions"]}
    flagged = {(problem.po_line_id, problem.kind) for problem in problems}
    result = {}
    for kind in matching.KINDS:
        a = {pair for pair in planted if pair[1] == kind}
        b = {pair for pair in flagged if pair[1] == kind}
        result[kind] = (len(a), len(b), len(a & b))
    return result


def accuracy(lines, seeds):
    people, bills = {}, {}
    for seed in seeds:
        conn, tables, problems, _ = run_once(lines, seed)
        for key, count in name_counts(conn, tables).items():
            people[key] = people.get(key, 0) + count
        for kind, counts in match_counts(tables, problems).items():
            bills[kind] = [a + b for a, b in zip(bills.get(kind, (0, 0, 0)), counts)]
        conn.close()
    known = people["known"]
    print(f"## Accuracy ({len(seeds)} data sets of {lines:,} PO lines)\n")
    print(table(["Supplier names on PO lines", "Lines", "Share"], [
        ("Vendor is in the master list", known, "100%"),
        ("- linked by plain text equality (baseline)", people["plain"], percent(people["plain"] / known)),
        ("- linked correctly by this tool", people["right"], percent(people["right"] / known)),
        ("- left for review", people["review"], percent(people["review"] / known)),
        ("- linked to the wrong supplier", people["wrong"], percent(people["wrong"] / known)),
        ("Vendor is not in the master list", people["unknown"], "100%"),
        ("- linked by mistake", people["unknown_linked"],
         percent(people["unknown_linked"] / people["unknown"] if people["unknown"] else None)),
    ]) + "\n")
    print(table(["Three-way match", "Planted", "Flagged", "Correct", "Precision", "Recall"], [
        (kind, planted, flagged, both, percent(both / flagged if flagged else None),
         percent(both / planted if planted else None))
        for kind, (planted, flagged, both) in bills.items()]) + "\n")


def quote_search(lines, seeds):
    """Order size search against trying every allowed size; landed cost against list price."""
    count = agree = rfqs = differ = 0
    tried = fast_time = slow_time = 0.0
    extra = []
    for seed in seeds:
        conn, _, problems, _ = run_once(lines, seed)
        cards = scorecard.build(conn, *PERIOD, problems)
        for rfq_id, annual in conn.execute("SELECT rfq_id, annual_qty FROM rfqs").fetchall():
            for quote in quotes.read_quotes(conn, rfq_id):
                best, seconds = timed(landed_cost.best_cost, quote, annual)
                fast_time += seconds
                brute, seconds = timed(every_size, quote, annual)
                slow_time += seconds
                tried += len(landed_cost.candidate_sizes(quote, annual))
                count += 1
                agree += abs(best.total - brute) < 1e-6
            offers = quotes.compare(conn, rfq_id, cards)
            best, cheapest = quotes.recommend(offers), quotes.lowest_list_price(offers)
            if best is None:
                continue
            rfqs += 1
            if best.quote_id != cheapest.quote_id:
                differ += 1
                extra.append(cheapest.cost.total / best.cost.total - 1)
        conn.close()
    print("## Quotes\n")
    print(table(["Measure", "Result"], [
        ("Quotes checked", count),
        ("Search finds the same cost as trying every order size", f"{agree} of {count}"),
        ("Average order sizes tried per quote", f"{tried / count:.1f}"),
        ("Search time against trying every size", f"{slow_time / fast_time:,.0f}x faster"),
        ("RFQs with a recommendation", rfqs),
        ("RFQs where the lowest list price is not the lowest landed cost",
         f"{differ} ({percent(differ / rfqs)})"),
        ("Average extra landed cost of the lowest list price in those RFQs",
         percent(sum(extra) / len(extra) if extra else None)),
    ]))


def methods(lines, seeds):
    """How often the rating methods and the award methods disagree."""
    agreements, awards, differ = [], 0, dict.fromkeys(["price_landed", "landed_value"], 0)
    forced, premiums = 0, []
    for seed in seeds:
        conn, _, problems, _ = run_once(lines, seed)
        cards = scorecard.build(conn, *PERIOD, problems)
        scores = {card.supplier_id: card.score for card in cards if card.grade != "NR"}
        by_cost = [r.supplier_id for r in cost_ratio.rate(conn, *PERIOD, problems)
                   if r.supplier_id in scores]
        agreements.append(cost_ratio.rank_agreement(list(scores), by_cost))
        for rfq_id, annual in conn.execute("SELECT rfq_id, annual_qty FROM rfqs").fetchall():
            offers = quotes.compare(conn, rfq_id, cards)
            candidates = quotes.candidates(conn, rfq_id, offers, cards)
            cheapest, dual = (split.best(candidates, annual, min_share=share)
                              for share in (0, split.SECOND_SOURCE_SHARE))
            forced += bool(cheapest) and len(cheapest.parts) == 2
            if cheapest and dual:
                premiums.append(dual.total / cheapest.total - 1)
            chosen = award.compare(offers, scores)
            if not chosen:
                continue
            price, landed, value = (choice.offer.quote_id for choice in chosen)
            awards += 1
            differ["price_landed"] += price != landed
            differ["landed_value"] += landed != value
        conn.close()
    print("\n## Methods\n")
    print(table(["Measure", "Result"], [
        ("Rank agreement of weighted points and cost ratio (lowest to highest seed)",
         f"{min(agreements):.2f} to {max(agreements):.2f}"),
        ("RFQs with an award", awards),
        ("Lowest price and lowest landed cost choose another quote",
         f"{differ['price_landed']} ({percent(differ['price_landed'] / awards)})"),
        ("Lowest landed cost and best value choose another quote",
         f"{differ['landed_value']} ({percent(differ['landed_value'] / awards)})"),
        ("RFQs that need two suppliers because of capacity", forced),
        (f"Extra yearly cost of a second source of at least "
         f"{split.SECOND_SOURCE_SHARE:.0%} (median, lowest to highest)",
         f"{percent(statistics.median(premiums))} ({percent(min(premiums))} to "
         f"{percent(max(premiums))})"),
    ]))


def every_size(quote, annual):
    low, high = landed_cost.size_limits(quote, annual)
    return min(landed_cost.cost_at(quote, annual, size).total
               for size in range(low, high + 1, quote.multiple))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true")
    quick = parser.parse_args().quick
    print(f"Python {platform.python_version()} on {platform.system()} {platform.machine()}\n")
    speed([1000] if quick else [5000, 20000, 50000])
    accuracy(*((1000, [1]) if quick else (10000, [1, 2, 3, 4, 5])))
    quote_search(*((1000, [1]) if quick else (10000, [1, 2, 3, 4, 5])))
    methods(*((1000, [1]) if quick else (10000, [1, 2, 3, 4, 5])))


if __name__ == "__main__":
    main()
