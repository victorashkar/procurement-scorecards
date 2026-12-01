"""Turn what a person typed in a form into values, or say what is wrong."""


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
