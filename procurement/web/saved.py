"""Let a page keep its inputs as the person's defaults (see settings.py)."""

from flask import g, redirect, request, url_for

from procurement import settings


def values(group):
    """The page's inputs: what was asked for, on top of what was saved."""
    return settings.merged(g.conn, group, request.args.to_dict())


def pick(group, values):
    """The inputs of a group among a page's values, to put in its save form."""
    return {name: values[name] for name in settings.SAVED[group] if name in values}


def add_save_route(pages, group, check):
    """POST <prefix>/settings saves the form after check(form) accepted it.

    check raises InputError for a wrong value, so nothing wrong is ever saved.
    The person is sent back to the page the form was on.
    """
    def save():
        check(request.form)
        settings.save(g.conn, group, request.form)
        back = request.form.get("back", "")
        # Only a path on this site, never another site.
        return redirect(back if back.startswith("/") and not back.startswith("//")
                        else url_for(f"{pages.name}.show"))

    pages.add_url_rule("/settings", "save_settings", save, methods=["POST"])
