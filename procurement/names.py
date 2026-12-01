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
