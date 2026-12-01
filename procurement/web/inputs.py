"""Turn what a person typed in a form into values, or say what is wrong."""

from collections import namedtuple

from procurement.parsing import parse_date

EARLIEST = "1900-01-01"

Period = namedtuple("Period", "start end")


class InputError(ValueError):
    """Shown to the person as it is."""


def whole_number(values, name, label, default, low, high):
    text = values.get(name, "").strip().replace(",", "")
    if not text:
        return default
    try:
        number = int(text)
    except ValueError:
        raise InputError(f"{label} must be a whole number, not {text!r}.") from None
    if not low <= number <= high:
        raise InputError(f"{label} must be between {low:,} and {high:,}, not {number:,}.")
    return number


def number(values, name, label, default, low, high):
    """A decimal number; a percentage such as 8% is read as 0.08."""
    text = values.get(name, "").strip().replace(",", "").replace("$", "")
    if not text:
        return default
    try:
        value = float(text[:-1]) / 100 if text.endswith("%") else float(text)
    except ValueError:
        raise InputError(f"{label} must be a number, not {text!r}.") from None
    if not low <= value <= high:  # also refuses "nan"
        raise InputError(f"{label} must be between {low:g} and {high:g}, not {text}.")
    return value


def period(values, default):
    """The start and end date, both included."""
    dates = []
    for name, label, fallback in zip(("start", "end"), ("From", "To"), default):
        text = values.get(name, "").strip()
        try:
            dates.append(parse_date(text) if text else fallback)
        except ValueError:
            raise InputError(f"{label} must be a date such as 2025-03-31, not {text!r}.") from None
    if dates[0] < EARLIEST:
        raise InputError(f"From must be {EARLIEST} or later, not {dates[0]}.")
    if dates[0] > dates[1]:
        raise InputError(f"From ({dates[0]}) is after To ({dates[1]}).")
    return Period(*dates)


def year_to_date(day):
    return Period(f"{day[:4]}-01-01", day)


def choice(values, name, label, options):
    """One of the options; the first is the default."""
    text = values.get(name, "").strip()
    if not text:
        return next(iter(options))
    if text not in options:
        raise InputError(f"{label} must be one of {', '.join(options)}, not {text!r}.")
    return text
