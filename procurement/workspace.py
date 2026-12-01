"""Build a ready-to-use database from a folder of CSV files, all or nothing."""

import os
from collections import namedtuple
from pathlib import Path

from procurement import db, loader, names

# A folder may hold this file to say where its data comes from. The generator
# writes one, so reports on made-up data say so.
SOURCE_NOTE = "source.txt"

Loaded = namedtuple("Loaded", "counts rejected matches")


def build(db_path, folder):
    """Load the folder, link supplier names and put the result at db_path.

    The work happens in a file next to it, so a failed load leaves whatever was
    at db_path untouched.
    """
    part = Path(f"{db_path}.part")
    part.unlink(missing_ok=True)
    conn = db.create(part)
    try:
        counts, rejected = loader.load_folder(conn, folder)
        conn.executemany("INSERT INTO rejected_rows VALUES (?, ?, ?)", rejected)
        conn.execute("INSERT INTO load_source VALUES (?)", (read_source(folder),))
        matches = names.link_po_lines(conn)
    except Exception:
        conn.close()
        part.unlink()
        raise
    conn.close()
    os.replace(part, db_path)
    return Loaded(counts, rejected, matches)


def read_source(folder):
    note = Path(folder) / SOURCE_NOTE
    if note.exists():
        return note.read_text(encoding="utf-8").strip()
    return f"CSV files from {Path(folder).name}"


def source(conn):
    return conn.execute("SELECT description FROM load_source").fetchone()[0]


def rejected_rows(conn):
    return [loader.Rejected(*row) for row in conn.execute("SELECT * FROM rejected_rows")]
