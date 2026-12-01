"""Send a table as a CSV download."""

import csv
import io

from flask import Response


def csv_file(name, headers, rows):
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\r\n")
    writer.writerow(headers)
    writer.writerows([safe(cell) for cell in row] for row in rows)
    return Response(text.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


def safe(cell):
    """Text starting with = + - @ would run as a formula in a spreadsheet, so it
    gets an apostrophe in front. Numbers are left alone."""
    if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + cell
    return "" if cell is None else cell


def dollars(cents):
    """A number a spreadsheet can add up, without dollar sign or commas."""
    return round(cents / 100, 2)
