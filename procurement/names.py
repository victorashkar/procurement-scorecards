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

    def _closest(self, cleaned):
        scored = sorted(
            ((similarity(cleaned, name), name) for name in self.by_clean_name),
            reverse=True,
        )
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
