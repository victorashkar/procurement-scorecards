"""Make the Flask app: database per request, shared template values, errors."""

from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, current_app, g, redirect, render_template, request, url_for

from procurement import db, workspace
from procurement.parsing import format_money
from procurement.report import percent
from procurement.web import (
    data_pages,
    invoice_pages,
    name_pages,
    overview_pages,
    quote_pages,
    spend_pages,
    supplier_pages,
)
from procurement.web.inputs import InputError

MAX_UPLOAD = 50 * 1024 * 1024
# Pages that work before any data is loaded.
OPEN_PAGES = {"data.show", "data.sample", "data.upload", "data.export_checks", "static"}


def create_app(db_path="workspace.db"):
    app = Flask(__name__)
    app.config["DB_PATH"] = Path(db_path)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD
    for module in (overview_pages, spend_pages, supplier_pages, quote_pages, invoice_pages,
                   name_pages, data_pages):
        app.register_blueprint(module.pages)
    app.add_template_filter(format_money, "money")
    app.add_template_filter(percent, "percent")
    app.before_request(refuse_other_sites)
    app.before_request(open_database)
    app.teardown_request(close_database)
    app.context_processor(shared_values)
    app.register_error_handler(InputError, bad_input)
    app.register_error_handler(404, not_found)
    app.register_error_handler(413, too_big)
    return app


def refuse_other_sites():
    """A page on another site must not be able to post into this app."""
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
        abort(403)


def open_database():
    path = current_app.config["DB_PATH"]
    try:
        g.conn = db.connect(path) if path.exists() else None
    except ValueError:  # made by another version: a new load replaces it
        g.conn = None
    has_orders = g.conn is not None and db.period(g.conn) is not None
    if not has_orders and request.endpoint and request.endpoint not in OPEN_PAGES:
        return redirect(url_for("data.show"))
    return None


def close_database(_error):
    conn = g.pop("conn", None)
    if conn is not None:
        conn.close()


def shared_values():
    conn = g.get("conn")
    return {"source": workspace.source(conn) if conn else None}


def bad_input(error):
    return render_template("message.html", title="Check your input", text=str(error)), 400


def not_found(_error):
    return render_template("message.html", title="Not found",
                           text="There is no such page or record in the loaded data."), 404


def too_big(_error):
    limit = MAX_UPLOAD // 1024 // 1024
    return render_template("message.html", title="Upload too large",
                           text=f"Together the files may be at most {limit} MB."), 413
