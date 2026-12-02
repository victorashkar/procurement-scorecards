"""Open the SQLite database."""

import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
VERSION = 4


def create(path=":memory:"):
    """Make a new, empty database. Refuses to overwrite an existing file."""
    if path != ":memory:" and Path(path).exists():
        raise FileExistsError(f"{path} already exists, delete it first")
    conn = connect(path, must_exist=False)
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


def connect(path, must_exist=True):
    """Open a database; rows can be read by column name."""
    if must_exist and not Path(path).exists():
        raise FileNotFoundError(f"{path} not found, run the load command first")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if must_exist:
        check_version(conn, path)
    return conn


def check_version(conn, path):
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError:
        version = None
    if version != VERSION:
        conn.close()
        raise ValueError(f"{path} was not made by this version, load the CSV files again")


def period(conn):
    """From the first order to the last thing recorded, or None without orders.

    Receipts and invoices come after their order, so ending at the last order
    would leave out lines that were already due and delivered.
    """
    first = conn.execute("SELECT min(order_date) FROM po_lines").fetchone()[0]
    if first is None:
        return None
    last = conn.execute(
        "SELECT max(day) FROM (SELECT max(order_date) AS day FROM po_lines "
        "UNION ALL SELECT max(receipt_date) FROM receipts "
        "UNION ALL SELECT max(invoice_date) FROM invoices)").fetchone()[0]
    return first, last


def last_order(conn):
    return conn.execute("SELECT max(order_date) FROM po_lines").fetchone()[0]
