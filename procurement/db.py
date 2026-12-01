"""Open the SQLite database."""

import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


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
    return conn


def period(conn):
    """First and last order date, or None when there are no orders."""
    first, last = conn.execute("SELECT min(order_date), max(order_date) FROM po_lines").fetchone()
    return (first, last) if first else None
