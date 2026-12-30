"""Administration of the shared data: import, purge, field configuration. Administrators only."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import bids, catalog
from .auth import admin_required, clear_confirmed, fresh_login_required
from .errors import safe_message
from .seclog import log_event

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("")
@admin_required
def index():
    return render_template("admin.html", uploads=bids.recent_uploads(), rows=bids.row_count())


@admin_bp.route("/import", methods=["POST"])
@admin_required
def import_file():
    file = request.files.get("file")
    if not file or not file.filename:
        flash("Choose a PDF file.")
        return redirect(url_for("main.data_page"))
    try:
        month, trips, rows, notes = bids.import_pdf(file.read(), file.filename, g.username)
    except Exception as exc:
        log_event("bid_import", "error", target=file.filename)
        flash(safe_message(exc))
        return redirect(url_for("main.data_page"))
    log_event("bid_import", target=file.filename, reason=f"{trips} trips, {rows} rows")
    flash(f"Import complete for {bids.month_label(month)}: {trips} trips, {rows} rows."
          + (" Check: " + "; ".join(notes) + "." if notes else ""))
    return redirect(url_for("main.data_page"))


@admin_bp.route("/purge", methods=["POST"])
@admin_required
@fresh_login_required
def purge():
    if not clear_confirmed():
        flash("Type CLEAR to confirm the purge.")
        return redirect(url_for("admin.index"))
    bids.purge()
    log_event("bid_purge")
    flash("All imported data was purged. Users' saved selections were kept.")
    return redirect(url_for("admin.index"))


@admin_bp.route("/fields", methods=["GET", "POST"])
@admin_required
def fields():
    if request.method == "POST":
        text = request.form.get("yaml", "")
        _cfg, errors = catalog.parse_config(text)
        if errors:
            for message in errors:
                flash(message)
            return render_template("fields.html", yaml_text=text, catalog=catalog.CATALOG), 400
        catalog.write_yaml_text(text)
        log_event("config_change", target="fields.yml")
        flash("Saved. Import the PDF again to apply changes to the imported fields.")
        return redirect(url_for("admin.fields"))
    return render_template("fields.html", yaml_text=catalog.read_yaml_text(), catalog=catalog.CATALOG)


@admin_bp.route("/fields/reset", methods=["POST"])
@admin_required
def fields_reset():
    catalog.write_yaml_text(catalog.default_yaml())
    log_event("config_change", target="fields.yml", reason="reset to defaults")
    flash("Default configuration restored. Import the PDF again to apply it.")
    return redirect(url_for("admin.fields"))
