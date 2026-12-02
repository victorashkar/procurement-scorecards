"""Build a ready-to-use database from a folder of CSV files, all or nothing."""

import os
from collections import namedtuple
from pathlib import Path

from procurement import db, loader, names, settings

# A folder may hold this file to say where its data comes from. The generator
# writes one, so reports on made-up data say so.
SOURCE_NOTE = "source.txt"

# kept: name decisions carried over from the database that was replaced.
Loaded = namedtuple("Loaded", "counts rejected matches kept")


def build(db_path, folder):
    """Load the folder, link supplier names and put the result at db_path.

    The work happens in a file next to it, so a failed load leaves whatever was
    at db_path untouched. Supplier names a person decided in the old database
    are decided the same way in the new one, as long as the typed name and the
    chosen supplier are still there. Saved settings are kept as they were.
    """
    decisions, saved = earlier_choices(db_path)
    part = Path(f"{db_path}.part")
    part.unlink(missing_ok=True)
    conn = db.create(part)
    try:
        counts, rejected = loader.load_folder(conn, folder)
        conn.executemany("INSERT INTO rejected_rows VALUES (?, ?, ?)", rejected)
        conn.execute("INSERT INTO load_source VALUES (?)", (read_source(folder),))
        matches = names.link_po_lines(conn)
        kept = names.reapply(conn, decisions)
        conn.executemany("INSERT INTO settings VALUES (?, ?)", saved)
        conn.commit()
    except Exception:
        conn.close()
        part.unlink()
        raise
    conn.close()
    os.replace(part, db_path)
    return Loaded(counts, rejected, matches, kept)


def earlier_choices(db_path):
    """What a person chose in the database at db_path: ([(typed name, supplier_id
    or None)], [(setting, value)])."""
    if not Path(db_path).exists():
        return [], []
    try:
        conn = db.connect(db_path)
    except ValueError:  # another version; its choices cannot be trusted
        return [], []
    try:
        decisions = conn.execute("SELECT supplier_name, supplier_id FROM name_decisions")
        return decisions.fetchall(), settings.everything(conn)
    finally:
        conn.close()


def read_source(folder):
    note = Path(folder) / SOURCE_NOTE
    if note.exists():
        return note.read_text(encoding="utf-8").strip()
    return f"CSV files from {Path(folder).name}"


def source(conn):
    return conn.execute("SELECT description FROM load_source").fetchone()[0]


def rejected_rows(conn):
    return [loader.Rejected(*row) for row in conn.execute("SELECT * FROM rejected_rows")]
