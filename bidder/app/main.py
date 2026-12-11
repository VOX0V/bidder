"""Pages and JSON routes for the shared bid data and the user's selection."""
from flask import Blueprint, jsonify, render_template, request

from . import bids, userdata
from .auth import login_required

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
@login_required
def home():
    return render_template("data.html")


@main_bp.route("/selection")
@login_required
def selection_page():
    return render_template("selection.html")


@main_bp.route("/api/data")
@login_required
def api_data():
    payload = bids.data_payload()
    payload["selected"] = userdata.selected_keys()
    return jsonify(payload)


@main_bp.route("/api/selection")
@login_required
def api_selection():
    trips = bids.trip_summaries()
    keys = userdata.selected_keys()
    return jsonify({"trips": [trips[k] for k in keys if k in trips], "missing": [k for k in keys if k not in trips]})


@main_bp.route("/api/selection", methods=["POST"])
@login_required
def api_selection_set():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("selected"), bool):
        return jsonify({"error": "Invalid request."}), 400
    try:
        userdata.set_selected(body.get("trip_key"), body["selected"])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"selected": body["selected"]})
