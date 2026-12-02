"""Load CSV files into SQLite and report every row that had to be refused.

A bad row never stops the load and is never silently fixed. It is put in a
list with the file, the line number and the reason, so someone can correct it.
"""

import csv
import sqlite3
from collections import namedtuple
from pathlib import Path

from procurement.landed_cost import INCOTERMS
from procurement.parsing import (
    parse_count,
    parse_credit_quantity,
    parse_date,
    parse_money,
    parse_quantity,
    parse_rate,
    parse_text,
    parse_yes_no,
)

Rejected = namedtuple("Rejected", "file line reason")

def parse_incoterm(text):
    """An Incoterms 2020 rule such as 'FOB' or 'ddp'."""
    rule = text.strip().upper()
    if rule not in INCOTERMS:
        raise ValueError(f"not an Incoterms 2020 rule: {text!r}")
    return rule


# For each table: CSV column -> (database column, parser).
# The order matters: a table must come after the tables it refers to.
TABLES = {
    "suppliers": {
        "supplier_id": ("supplier_id", parse_text),
        "name": ("name", parse_text),
        "country": ("country", parse_text),
        "payment_days": ("payment_days", parse_count),
    },
    "items": {
        "item_id": ("item_id", parse_text),
        "description": ("description", parse_text),
        "category": ("category", parse_text),
        "receipt_required": ("receipt_required", parse_yes_no),
    },
    "contracts": {
        "contract_id": ("contract_id", parse_text),
        "supplier_id": ("supplier_id", parse_text),
        "item_id": ("item_id", parse_text),
        "unit_price": ("unit_price_cents", parse_money),
        "start_date": ("start_date", parse_date),
        "end_date": ("end_date", parse_date),
    },
    "po_lines": {
        "po_line_id": ("po_line_id", parse_text),
        "po_number": ("po_number", parse_text),
        "order_date": ("order_date", parse_date),
        "supplier_name": ("supplier_name", parse_text),
        "item_id": ("item_id", parse_text),
        "quantity": ("quantity", parse_quantity),
        "unit_price": ("unit_price_cents", parse_money),
        "promised_date": ("promised_date", parse_date),
    },
    "receipts": {
        "receipt_id": ("receipt_id", parse_text),
        "po_line_id": ("po_line_id", parse_text),
        "receipt_date": ("receipt_date", parse_date),
        "quantity": ("quantity", parse_quantity),
        "rejected": ("rejected", parse_count),
    },
    "invoices": {
        "invoice_id": ("invoice_id", parse_text),
        "invoice_number": ("invoice_number", parse_text),
        "po_line_id": ("po_line_id", parse_text),
        "invoice_date": ("invoice_date", parse_date),
        "quantity": ("quantity", parse_credit_quantity),
        "unit_price": ("unit_price_cents", parse_money),
    },
    "fx_rates": {
        "currency": ("currency", parse_text),
        "usd_per_unit": ("usd_per_unit", parse_rate),
    },
    "rfqs": {
        "rfq_id": ("rfq_id", parse_text),
        "item_id": ("item_id", parse_text),
        "annual_qty": ("annual_qty", parse_quantity),
    },
    "quotes": {
        "quote_id": ("quote_id", parse_text),
        "rfq_id": ("rfq_id", parse_text),
        "supplier_id": ("supplier_id", parse_text),
        "currency": ("currency", parse_text),
        "min_order_qty": ("min_order_qty", parse_quantity),
        "order_multiple": ("order_multiple", parse_quantity),
        "freight_per_order": ("freight_order_cents", parse_money),
        "freight_per_unit": ("freight_unit_cents", parse_money),
        "duty_rate": ("duty_rate", parse_rate),
        "lead_time_days": ("lead_time_days", parse_count),
        "payment_days": ("payment_days", parse_count),
        "discount_rate": ("discount_rate", parse_rate),
        "discount_days": ("discount_days", parse_count),
        "incoterm": ("incoterm", parse_incoterm),
        "capacity": ("capacity", parse_count),
    },
    "price_breaks": {
        "quote_id": ("quote_id", parse_text),
        "from_qty": ("from_qty", parse_quantity),
        "unit_price": ("unit_price_cents", parse_money),
    },
}


# Columns a file may leave out, and the value they then get.
OPTIONAL = {
    ("items", "receipt_required"): "yes",
    ("quotes", "discount_rate"): "0",
    ("quotes", "discount_days"): "0",
    ("quotes", "incoterm"): "FCA",
    ("quotes", "capacity"): "0",
}


def load_folder(conn, folder):
    """Load every known CSV in the folder.

    Returns ({table: rows loaded}, [Rejected, ...]). A missing file is fine,
    for example when there are no quotes yet.
    """
    counts, rejected = {}, []
    for table in TABLES:
        path = Path(folder) / f"{table}.csv"
        if path.exists():
            try:
                counts[table], bad = load_file(conn, table, path)
            except (UnicodeDecodeError, csv.Error) as error:
                raise ValueError(f"{path.name} is not a UTF-8 CSV file: {error}") from error
            rejected.extend(bad)
    if not counts:
        raise FileNotFoundError(f"no known CSV files in {folder}")
    conn.commit()
    return counts, rejected


def load_file(conn, table, path):
    """Load one CSV. Returns (rows loaded, [Rejected, ...])."""
    columns = TABLES[table]
    names = ", ".join(db_column for db_column, _ in columns.values())
    marks = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({names}) VALUES ({marks})"

    loaded, rejected = 0, []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        present = reader.fieldnames or []
        missing = [c for c in columns if c not in present and (table, c) not in OPTIONAL]
        if missing:
            raise ValueError(f"{Path(path).name} lacks column(s): {', '.join(missing)}")
        for row in reader:
            try:
                values = _parse_row(table, row, columns)
                conn.execute(sql, values)
                loaded += 1
            except sqlite3.IntegrityError as error:
                reason = _broken_rule(conn, table, values, error)
                rejected.append(Rejected(Path(path).name, reader.line_num, reason))
            except ValueError as error:
                rejected.append(Rejected(Path(path).name, reader.line_num, str(error)))
    return loaded, rejected


def _broken_rule(conn, table, values, error):
    """Say in words why SQLite refused a row."""
    if "UNIQUE" in str(error):
        key = str(error).split(": ")[1].replace(f"{table}.", "")
        return f"{key}: already used by an earlier row"
    if "FOREIGN KEY" in str(error):
        by_column = dict(zip((column for column, _ in TABLES[table].values()), values))
        for link in conn.execute(f"PRAGMA foreign_key_list({table})").fetchall():
            parent, value = link["table"], by_column.get(link["from"])
            key = next(row["name"] for row in conn.execute(f"PRAGMA table_info({parent})")
                       if row["pk"])
            found = conn.execute(f"SELECT 1 FROM {parent} WHERE {key} = ?", (value,)).fetchone()
            if value is not None and not found:
                return f"{link['from']}: {value!r} is not in {parent}.csv"
    if "CHECK" in str(error) and table == "receipts":
        return "rejected: more units rejected than received"
    return str(error)


def _parse_row(table, row, columns):
    values = []
    for csv_column, (_, parser) in columns.items():
        text = row.get(csv_column) or OPTIONAL.get((table, csv_column), "")
        try:
            # A short row gives None for its missing cells.
            values.append(parser(text))
        except ValueError as error:
            raise ValueError(f"{csv_column}: {error}") from None
    return values
