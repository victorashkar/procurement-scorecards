"""Inputs a person saved as their own defaults, kept in the database.

Only names listed in SAVED can be stored, and the pages check every value
before it is saved, so a stored value is always one a page accepts.
"""

SAVED = {
    "suppliers": ("weight_on_time", "weight_quality", "weight_fill", "weight_price",
                  "weight_billing", "min_lines"),
    "quotes": ("order_cost", "carrying_rate", "capital_rate", "reject_cost_share",
               "price_weight", "second_share"),
    "invoices": ("price_share", "price_limit", "qty_share"),
}


def load(conn, group):
    """{name: text} saved for a group of inputs."""
    names = SAVED[group]
    marks = ", ".join("?" for _ in names)
    return dict(conn.execute(f"SELECT name, value FROM settings WHERE name IN ({marks})", names))


def save(conn, group, values):
    """Store the group's inputs found in values; the others of the group are forgotten."""
    names = SAVED[group]
    conn.executemany("DELETE FROM settings WHERE name = ?", [(name,) for name in names])
    conn.executemany("INSERT INTO settings VALUES (?, ?)",
                     [(name, str(values[name]).strip()) for name in names
                      if str(values.get(name, "")).strip()])
    conn.commit()


def merged(conn, group, asked):
    """What the page was asked for, on top of what was saved."""
    return {**load(conn, group), **{name: asked[name] for name in asked}}


def everything(conn):
    """[(name, value)] of every saved input."""
    return [tuple(row) for row in conn.execute("SELECT name, value FROM settings ORDER BY name")]
