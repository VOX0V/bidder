"""Pages and JSON routes for the shared bid data and the user's selection."""
import re

from flask import Blueprint, jsonify, render_template, request

from . import bids, userdata
from .auth import login_required
from .userdata import KEY_RE

main_bp = Blueprint("main", __name__)
PAIRING_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,32}")


@main_bp.route("/")
@login_required
def home():
    return render_template("monthly.html")


@main_bp.route("/pairings")
@login_required
def pairings_page():
    return render_template("pairings.html")


@main_bp.route("/api/pairings")
@login_required
def api_pairings():
    payload = bids.pairings_payload()
    payload["pay"] = userdata.pay_settings()
    payload["marks"] = userdata.marks()
    return jsonify(payload)


@main_bp.route("/api/pairing")
@login_required
def api_pairing():
    pairing_id = request.args.get("id", "")
    if not PAIRING_ID_RE.fullmatch(pairing_id):
        return jsonify({"error": "Invalid pairing id."}), 400
    detail = bids.pairing_detail(pairing_id)
    if detail is None:
        return jsonify({"error": "Pairing not found."}), 404
    return jsonify(detail)


@main_bp.route("/data")
@login_required
def data_page():
    return render_template("data.html")


@main_bp.route("/api/monthly")
@login_required
def api_monthly():
    payload = bids.monthly_payload()
    payload["selected"] = userdata.selected_keys()
    payload["off_days"] = userdata.off_days()
    payload["marks"] = userdata.marks()
    payload["min_gap"] = userdata.min_gap()
    return jsonify(payload)


@main_bp.route("/api/trip")
@login_required
def api_trip():
    key = request.args.get("key", "")
    if not KEY_RE.fullmatch(key):
        return jsonify({"error": "Invalid trip key."}), 400
    detail = bids.trip_detail(key)
    if detail is None:
        return jsonify({"error": "Trip not found."}), 404
    return jsonify(detail)


@main_bp.route("/selection")
@login_required
def selection_page():
    return render_template("selection.html")


@main_bp.route("/api/data")
@login_required
def api_data():
    payload = bids.data_payload()
    payload["selected"] = userdata.selected_keys()
    payload["off_days"] = userdata.off_days()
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


@main_bp.route("/api/off-day", methods=["POST"])
@login_required
def api_off_day_set():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("off"), bool):
        return jsonify({"error": "Invalid request."}), 400
    try:
        userdata.set_off_day(body.get("day"), body["off"])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"off": body["off"]})


@main_bp.route("/api/pairing-mark", methods=["POST"])
@login_required
def api_pairing_mark():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Invalid request."}), 400
    try:
        userdata.set_mark(body.get("pairing_id"), body.get("mark"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"mark": body["mark"]})
