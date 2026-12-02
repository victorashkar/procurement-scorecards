"""Link supplier names as typed on POs to the supplier master list.

Spend by supplier is wrong if 'ACME MFG' and 'Acme Manufacturing, Inc.' count
as two suppliers. Matching goes from certain to less certain:

1. Clean both names (case, punctuation, legal suffix, abbreviations).
2. If the cleaned names are equal, link them.
3. Otherwise compare spelling. Link only when the best candidate is close AND
   clearly better than the second best. If not, leave it for a person.
"""

import re
from collections import namedtuple
from difflib import SequenceMatcher

LEGAL_SUFFIXES = {"inc", "llc", "ltd", "corp", "co", "company", "corporation",
                  "limited", "incorporated", "gmbh", "plc"}
ABBREVIATIONS = {"mfg": "manufacturing", "intl": "international", "ind": "industrial",
                 "tech": "technologies", "mat": "materials", "prod": "products"}


def clean(name):
    """'ACME Mfg., Inc.' -> 'acme manufacturing'."""
    words = re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("&", " and ")).split()
    # Only drop suffixes from the end, and never the whole name.
    while len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(ABBREVIATIONS.get(word, word) for word in words)


# supplier_id is None when the name needs a person to decide.
Match = namedtuple("Match", "supplier_id method score")


class NameMatcher:
    """Matches typed names against one supplier master list."""

    def __init__(self, suppliers, min_score=0.90, min_lead=0.03):
        """suppliers: iterable of (supplier_id, name)."""
        self.min_score = min_score
        self.min_lead = min_lead
        self.by_clean_name = {}
        for supplier_id, name in suppliers:
            self.by_clean_name.setdefault(clean(name), []).append(supplier_id)

    def match(self, typed):
        cleaned = clean(typed)
        ids = self.by_clean_name.get(cleaned, [])
        if len(ids) == 1:
            return Match(ids[0], "exact", 1.0)
        if len(ids) > 1:  # two master records look the same once cleaned
            return Match(None, "review", 1.0)
        return self._closest(cleaned)

    def candidates(self, typed):
        """[(similarity, supplier_id)] of all suppliers, closest first."""
        return [(score, supplier_id) for score, name in self._scored(clean(typed))
                for supplier_id in self.by_clean_name[name]]

    def _scored(self, cleaned):
        return sorted(((similarity(cleaned, name), name) for name in self.by_clean_name),
                      reverse=True)

    def _closest(self, cleaned):
        scored = self._scored(cleaned)
        if not scored:
            return Match(None, "review", 0.0)
        best, name = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        ids = self.by_clean_name[name]
        if best >= self.min_score and best - second >= self.min_lead and len(ids) == 1:
            return Match(ids[0], "similar", best)
        return Match(None, "review", best)


def similarity(a, b):
    """1.0 for equal text, 0.0 for nothing in common."""
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def link_po_lines(conn, **limits):
    """Fill po_lines.supplier_id. Returns {typed name: Match}."""
    matcher = NameMatcher(conn.execute("SELECT supplier_id, name FROM suppliers"), **limits)
    # Work on distinct names: there are far fewer of them than PO lines.
    typed_names = [row[0] for row in conn.execute("SELECT DISTINCT supplier_name FROM po_lines")]
    matches = {typed: matcher.match(typed) for typed in typed_names}
    conn.executemany(
        "UPDATE po_lines SET supplier_id = ? WHERE supplier_name = ?",
        [(match.supplier_id, typed) for typed, match in matches.items()],
    )
    conn.commit()
    return matches


Open = namedtuple("Open", "typed lines spend_cents candidates")


def review_queue(conn, how_many=3):
    """Typed names nobody has decided yet, most spend first."""
    matcher = NameMatcher(conn.execute("SELECT supplier_id, name FROM suppliers"))
    rows = conn.execute(
        "SELECT supplier_name, count(*), sum(quantity * unit_price_cents) AS spend "
        "FROM po_lines WHERE supplier_id IS NULL "
        "AND supplier_name NOT IN (SELECT supplier_name FROM name_decisions) "
        "GROUP BY supplier_name ORDER BY spend DESC, supplier_name").fetchall()
    return [Open(typed, lines, cents, matcher.candidates(typed)[:how_many])
            for typed, lines, cents in rows]


def decide(conn, typed, supplier_id):
    """Link every PO line with this typed name; None means not in the master list."""
    lines = conn.execute("SELECT count(*) FROM po_lines WHERE supplier_name = ?",
                         (typed,)).fetchone()[0]
    if not lines:
        raise ValueError(f"no PO line has the supplier name {typed!r}")
    if supplier_id is not None and not conn.execute(
            "SELECT 1 FROM suppliers WHERE supplier_id = ?", (supplier_id,)).fetchone():
        raise ValueError(f"no supplier {supplier_id!r}")
    conn.execute("INSERT INTO name_decisions VALUES (?, ?) "
                 "ON CONFLICT (supplier_name) DO UPDATE SET supplier_id = excluded.supplier_id",
                 (typed, supplier_id))
    conn.execute("UPDATE po_lines SET supplier_id = ? WHERE supplier_name = ?",
                 (supplier_id, typed))
    conn.commit()


def reapply(conn, earlier):
    """Decide again what was decided in an earlier load. Returns how many held.

    A decision is dropped when no PO line has the typed name any more, or when
    the chosen supplier is no longer in the master list.
    """
    kept = 0
    for typed, supplier_id in earlier:
        try:
            decide(conn, typed, supplier_id)
        except ValueError:
            continue
        kept += 1
    return kept


def undo(conn, typed):
    """Forget a decision, so the name is open again."""
    if not conn.execute("DELETE FROM name_decisions WHERE supplier_name = ?", (typed,)).rowcount:
        raise ValueError(f"there is no decision about {typed!r}")
    conn.execute("UPDATE po_lines SET supplier_id = NULL WHERE supplier_name = ?", (typed,))
    conn.commit()


def decisions(conn):
    """[(typed name, supplier name or None)]"""
    return conn.execute("SELECT d.supplier_name, s.name FROM name_decisions d "
                        "LEFT JOIN suppliers s USING (supplier_id) ORDER BY 1").fetchall()
