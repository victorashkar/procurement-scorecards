"""Turn text from CSV files into safe Python values.

Money is kept as whole cents (an int), because adding floats such as
0.1 + 0.2 slowly loses pennies.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Far above any real order; keeps quantity x price inside SQLite's 64-bit integers.
LARGEST = 1_000_000_000


def parse_money(text):
    """'$1,234.50' -> 123450 (cents). Raises ValueError if it is not money."""
    cleaned = text.strip().replace("$", "").replace(",", "")
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"not a money amount: {text!r}") from None
    if not amount.is_finite():
        raise ValueError(f"not a money amount: {text!r}")
    if amount < 0:
        raise ValueError(f"money amount is negative: {text!r}")
    if amount > LARGEST:
        raise ValueError(f"money amount is too large: {text!r}")
    return to_cents(amount)


def to_cents(amount):
    """Round a Decimal dollar amount to whole cents, half a cent goes up."""
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_money(cents):
    """123450 -> '$1,234.50'."""
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def parse_date(text):
    """Accept 2025-03-31 or 03/31/2025 and return the ISO form as text.

    ISO text sorts in date order, so SQLite can compare dates directly.
    """
    text = text.strip()
    try:
        if "/" in text:
            month, day, year = text.split("/")
            return date(int(year), int(month), int(day)).isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"not a date: {text!r}") from None


def parse_quantity(text):
    """Whole, positive number of units."""
    number = parse_count(text)
    if number == 0:
        raise ValueError("quantity must be above zero")
    return number


def parse_credit_quantity(text):
    """Whole number of units, not zero; below zero on a credit note."""
    text = text.strip()
    if text.startswith("-"):
        return -parse_quantity(text[1:])
    return parse_quantity(text)


def parse_count(text):
    """Whole number of units, zero allowed (for example rejected units)."""
    try:
        number = int(text.strip().replace(",", ""))
    except ValueError:
        raise ValueError(f"not a whole number: {text!r}") from None
    if number < 0:
        raise ValueError(f"number is negative: {text!r}")
    if number > LARGEST:
        raise ValueError(f"number is too large: {text!r}")
    return number


def parse_rate(text):
    """A fraction such as '0.045', or a percentage such as '4.5%'. Kept as text."""
    text = text.strip()
    try:
        rate = Decimal(text[:-1]) / 100 if text.endswith("%") else Decimal(text)
    except InvalidOperation:
        raise ValueError(f"not a rate: {text!r}") from None
    if not rate.is_finite() or rate < 0:
        raise ValueError(f"not a rate: {text!r}")
    return str(rate)


def parse_yes_no(text):
    """'yes' or 'no' (also y/n, true/false, 1/0) -> 1 or 0."""
    answer = text.strip().lower()
    if answer in ("yes", "y", "true", "1"):
        return 1
    if answer in ("no", "n", "false", "0"):
        return 0
    raise ValueError(f"not yes or no: {text!r}")


def parse_text(text):
    """Required text."""
    text = text.strip()
    if not text:
        raise ValueError("value is missing")
    return text
