"""Command line: python -m procurement <command>."""

import argparse
import sqlite3
import sys
from pathlib import Path

from procurement import db, generate, loader, matching, names, quotes, report, scorecard


def cmd_generate(args):
    tables = generate.Generator(args.lines, args.suppliers, args.seed).build()
    generate.write_csvs(tables, args.out)
    print(f"Wrote synthetic data for {args.lines} PO lines to {args.out}")


def cmd_load(args):
    conn = db.create(args.db)
    try:
        counts, rejected = loader.load_folder(conn, args.data)
        matches = names.link_po_lines(conn)
    except Exception:
        # Do not leave a half-filled database behind.
        conn.close()
        Path(args.db).unlink()
        raise
    for table, count in counts.items():
        print(f"{table}: {count} rows")
    for bad in rejected:
        print(f"REJECTED {bad.file} line {bad.line}: {bad.reason}")
    unlinked = sum(match.supplier_id is None for match in matches.values())
    print(f"{len(matches)} supplier spellings, {unlinked} need review")
    conn.close()


def cmd_report(args):
    conn = db.connect(args.db)
    problems = matching.match_all(conn)
    cards = scorecard.build(conn, args.start, args.end, problems)
    matcher = names.NameMatcher(conn.execute("SELECT supplier_id, name FROM suppliers"))
    unlinked = {row[0]: matcher.match(row[0]) for row in conn.execute(
        "SELECT DISTINCT supplier_name FROM po_lines WHERE supplier_id IS NULL")}
    sections = [f"# Procurement report, {args.start} to {args.end}",
                report.spending(conn, args.start, args.end), report.scorecards(cards),
                report.invoice_problems(problems), report.name_review(unlinked)]
    Path(args.out).write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}")
    conn.close()


def cmd_quotes(args):
    conn = db.connect(args.db)
    cards = scorecard.build(conn, args.start, args.end)
    rfqs = args.rfq or [row[0] for row in conn.execute("SELECT rfq_id FROM rfqs ORDER BY 1")]
    for rfq_id in rfqs:
        offers = quotes.compare(conn, rfq_id, cards)
        print(report.quote_comparison(conn, rfq_id, offers) + "\n")
    conn.close()


def build_parser():
    parser = argparse.ArgumentParser(prog="python -m procurement")
    commands = parser.add_subparsers(dest="command", required=True)

    cmd = commands.add_parser("generate", help="write synthetic CSV files")
    cmd.add_argument("--out", default="data")
    cmd.add_argument("--lines", type=int, default=5000)
    cmd.add_argument("--suppliers", type=int, default=60)
    cmd.add_argument("--seed", type=int, default=7)
    cmd.set_defaults(run=cmd_generate)

    cmd = commands.add_parser("load", help="load CSV files into a new database")
    cmd.add_argument("--data", default="data")
    cmd.add_argument("--db", default="procurement.db")
    cmd.set_defaults(run=cmd_load)

    for name, run, text in (("report", cmd_report, "write the spend and scorecard report"),
                            ("quotes", cmd_quotes, "compare quotes on landed cost")):
        cmd = commands.add_parser(name, help=text)
        cmd.add_argument("--db", default="procurement.db")
        cmd.add_argument("--start", default="2024-01-01")
        cmd.add_argument("--end", default="2025-12-31")
        cmd.set_defaults(run=run)
        if name == "report":
            cmd.add_argument("--out", default="report.md")
        else:
            cmd.add_argument("rfq", nargs="*", help="RFQ ids, all if left out")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.run(args)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
