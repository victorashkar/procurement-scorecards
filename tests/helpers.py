"""Small builders so each test only states the facts it cares about."""

from procurement import db


def empty_db():
    """A database with two suppliers, two goods and one service."""
    conn = db.create()
    conn.executemany(
        "INSERT INTO suppliers VALUES (?, ?, ?, ?)",
        [("S1", "Acme Steel Inc", "US", 30), ("S2", "Bolt Works LLC", "US", 30)],
    )
    conn.executemany(
        "INSERT INTO items VALUES (?, ?, ?, ?)",
        [("I1", "Steel bar", "Metals", 1), ("I2", "Hex bolt", "Fasteners", 1),
         ("I3", "Machine repair", "Services", 0)],
    )
    return conn


def add_po(conn, line, supplier="S1", item="I1", quantity=100, price=1000,
           ordered="2025-01-01", promised="2025-01-31"):
    conn.execute(
        "INSERT INTO po_lines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (line, "PO-" + line, ordered, supplier or "?", supplier, item,
         quantity, price, promised),
    )


def add_receipt(conn, line, quantity=100, rejected=0, received="2025-01-30"):
    number = conn.execute("SELECT count(*) FROM receipts").fetchone()[0] + 1
    conn.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?)",
                 (f"R{number}", line, received, quantity, rejected))


def add_invoice(conn, line, quantity=100, price=1000, number=None, dated="2025-02-01"):
    count = conn.execute("SELECT count(*) FROM invoices").fetchone()[0] + 1
    conn.execute("INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?)",
                 (f"V{count}", number or f"INV-{count}", line, dated, quantity, price))


def add_contract(conn, contract, supplier="S1", item="I1", price=1000,
                 start="2025-01-01", end="2025-12-31"):
    conn.execute("INSERT INTO contracts VALUES (?, ?, ?, ?, ?, ?)",
                 (contract, supplier, item, price, start, end))
