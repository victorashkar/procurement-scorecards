"""Load data: the generated sample or a person's own CSV files."""

import tempfile
from pathlib import Path

from flask import Blueprint, current_app, g, redirect, render_template, request, url_for

from procurement import generate, loader, workspace
from procurement.web.inputs import InputError, whole_number

pages = Blueprint("data", __name__)

# Without these there is nothing to analyse.
REQUIRED = ("suppliers", "items", "po_lines")


@pages.get("/data")
def show():
    tables, rejected = [], []
    if g.conn:
        tables = [(table, g.conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
                  for table in loader.TABLES]
        rejected = workspace.rejected_rows(g.conn)
    return render_template("data.html", tables=tables, rejected=rejected,
                           columns=loader.TABLES, optional=loader.OPTIONAL, required=REQUIRED)


@pages.post("/data/sample")
def sample():
    lines = whole_number(request.form, "lines", "PO lines", 5000, 50, 50_000)
    suppliers = whole_number(request.form, "suppliers", "Suppliers", 60, 2, 128)
    seed = whole_number(request.form, "seed", "Seed", 7, 0, 1_000_000)
    with tempfile.TemporaryDirectory() as folder:
        generate.write_sample(folder, lines, suppliers, seed)
        workspace.build(current_app.config["DB_PATH"], folder)
    return redirect(url_for("data.show"))


@pages.post("/data/upload")
def upload():
    files = [file for file in request.files.getlist("files") if file.filename]
    if not files:
        raise InputError("Choose the CSV files to load first.")
    # Only known file names are written, so a name can never point elsewhere.
    known = {f"{table}.csv" for table in loader.TABLES} | {workspace.SOURCE_NOTE}
    unknown = sorted(file.filename for file in files if file.filename not in known)
    if unknown:
        raise InputError(f"Unknown file name(s): {', '.join(unknown)}. "
                         f"Use {', '.join(sorted(known))}.")
    missing = [f"{table}.csv" for table in REQUIRED
               if f"{table}.csv" not in {file.filename for file in files}]
    if missing:
        raise InputError(f"These files are also needed: {', '.join(missing)}. "
                         "A load replaces all data, so choose every file together.")
    with tempfile.TemporaryDirectory() as folder:
        for file in files:
            file.save(Path(folder) / file.filename)
        note = Path(folder) / workspace.SOURCE_NOTE
        if not note.exists():
            note.write_text("uploaded CSV files: "
                            + ", ".join(sorted(file.filename for file in files)), encoding="utf-8")
        try:
            workspace.build(current_app.config["DB_PATH"], folder)
        except ValueError as error:
            raise InputError(f"Nothing was loaded: {error}") from error
    return redirect(url_for("data.show"))
