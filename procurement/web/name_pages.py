"""Supplier names the matcher left open: link them or say they are not ours."""

from flask import Blueprint, g, redirect, render_template, request, url_for

from procurement import names
from procurement.web.inputs import InputError

pages = Blueprint("names", __name__, url_prefix="/names")

NOT_LISTED = "none"


@pages.get("/")
def show():
    suppliers = g.conn.execute("SELECT supplier_id, name FROM suppliers ORDER BY name").fetchall()
    return render_template(
        "names.html", queue=names.review_queue(g.conn), suppliers=suppliers,
        name_of=dict(suppliers), decisions=names.decisions(g.conn), not_listed=NOT_LISTED)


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
