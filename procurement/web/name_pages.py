"""Supplier names the matcher left open: link them or say they are not ours."""

from flask import Blueprint, g, redirect, render_template, request, url_for

from procurement import names
from procurement.web.export import csv_file, dollars
from procurement.web.inputs import InputError

pages = Blueprint("names", __name__, url_prefix="/names")

NOT_LISTED = "none"


@pages.get("/")
def show():
    suppliers = g.conn.execute("SELECT supplier_id, name FROM suppliers ORDER BY name").fetchall()
    return render_template(
        "names.html", queue=names.review_queue(g.conn), suppliers=suppliers,
        name_of=dict(suppliers), decisions=names.decisions(g.conn), not_listed=NOT_LISTED)


@pages.get("/review.csv")
def export():
    """The open names with their closest suppliers, to decide away from the app."""
    name_of = dict(g.conn.execute("SELECT supplier_id, name FROM suppliers"))
    rows = []
    for open_name in names.review_queue(g.conn):
        closest = [cell for score, supplier_id in open_name.candidates
                   for cell in (supplier_id, name_of[supplier_id], round(score, 4))]
        rows.append((open_name.typed, open_name.lines, dollars(open_name.spend_cents), *closest))
    headers = ["typed_name", "lines", "spend_usd"]
    for place in range(1, 4):
        headers += [f"closest_{place}_id", f"closest_{place}", f"similarity_{place}"]
    return csv_file("names_to_review", headers, rows)


@pages.post("/decide")
def decide():
    chosen = request.form.get("supplier_id", "")
    if not chosen:
        raise InputError("Choose a supplier for the name first.")
    try:
        names.decide(g.conn, request.form.get("typed", ""),
                     None if chosen == NOT_LISTED else chosen)
    except ValueError as error:
        raise InputError(f"Nothing was changed: {error}.") from error
    return redirect(url_for("names.show"))


@pages.post("/undo")
def undo():
    try:
        names.undo(g.conn, request.form.get("typed", ""))
    except ValueError as error:
        raise InputError(f"Nothing was changed: {error}.") from error
    return redirect(url_for("names.show"))
