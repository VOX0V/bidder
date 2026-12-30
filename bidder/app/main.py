"""Pages and JSON routes for the shared bid data and the user's selection."""
import re

from flask import Blueprint, Response, jsonify, render_template, request

from . import bids, catalog, export, suggest, summary, userdata
from .auth import login_required
from .userdata import KEY_RE

main_bp = Blueprint("main", __name__)
PAIRING_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,32}")


MONTH_RE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def _month_choice():
    """Choices of the month selector of the Filters bar."""
    saved = userdata.filters().get("month")
    return {"months": [(m, bids.month_label(m)) for m in bids.months()], "month": bids.pick_month(saved)}


@main_bp.route("/")
@login_required
def home():
    return render_template("monthly.html", **_month_choice())


@main_bp.route("/pairings")
@login_required
def pairings_page():
    return render_template("pairings.html", **_month_choice())


@main_bp.route("/api/pairings")
@login_required
def api_pairings():
    payload = bids.pairings_payload()
    payload["pay"] = userdata.pay_settings()
    payload["marks"] = userdata.marks()
    payload["filters"] = userdata.filters()
    return jsonify(payload)


@main_bp.route("/api/pairing")
@login_required
def api_pairing():
    pairing_id = request.args.get("id", "")
    if not PAIRING_ID_RE.fullmatch(pairing_id):
        return jsonify({"error": "Invalid pairing id."}), 400
    month = request.args.get("month", "")
    if not MONTH_RE.fullmatch(month):
        return jsonify({"error": "Invalid month."}), 400
    detail = bids.pairing_detail(pairing_id, month)
    if detail is None:
        return jsonify({"error": "Pairing not found."}), 404
    return jsonify(detail)


@main_bp.route("/data")
@login_required
def data_page():
    return render_template("data.html")


@main_bp.route("/data/export.xlsx")
@login_required
def data_export():
    payload = bids.data_payload()
    body = export.build_xlsx(payload["columns"], payload["rows"])
    return Response(body, mimetype=export.XLSX_MIME, headers={
        "Content-Disposition": 'attachment; filename="bidder-data.xlsx"', "Cache-Control": "no-store"})


@main_bp.route("/api/monthly")
@login_required
def api_monthly():
    payload = bids.monthly_payload()
    payload["selected"] = userdata.selected_keys()
    payload["off_days"] = userdata.off_days()
    payload["marks"] = userdata.marks()
    payload["min_gap"] = userdata.prefs()["min_gap"]
    payload["position"] = userdata.prefs()["position"]
    payload["vac"] = userdata.vac_days()
    payload["vac_types"] = catalog.load_vacation()[0]["types"]
    payload["filters"] = userdata.filters()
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


@main_bp.route("/api/selection/bulk", methods=["POST"])
@login_required
def api_selection_bulk():
    body = request.get_json(silent=True)
    keys = body.get("trip_keys") if isinstance(body, dict) else None
    if not isinstance(keys, list) or not keys or len(keys) > 200:
        return jsonify({"error": "Invalid request."}), 400
    try:
        for key in keys:
            userdata.set_selected(key, True)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"added": len(keys)})


@main_bp.route("/api/suggest")
@login_required
def api_suggest():
    position = userdata.prefs()["position"]
    month = bids.pick_month(userdata.filters().get("month"))
    average = bids.blocking_averages(month).get(position) if month else None
    if position is None:
        return jsonify({"error": "Set your position in My account to get a suggestion."}), 400
    if average is None:
        return jsonify({"error": "No blocking average for your position: import the bid package PDF again."}), 400
    margin = catalog.load_monthly()[0]["target_margin"]
    trips = [t for t in bids.monthly_payload()["trips"] if (t["trip_start"] or "").startswith(month)]
    keys = {t["trip_key"] for t in trips}
    rules, rules_error = suggest.load_rules()
    result = suggest.compute(trips, [k for k in userdata.selected_keys() if k in keys], userdata.off_days(), userdata.marks(),
                             userdata.prefs()["min_gap"], round((average - margin) * 60), round((average + margin) * 60), rules)
    result["rules_error"] = rules_error
    return jsonify(result)


@main_bp.route("/api/filters", methods=["POST"])
@login_required
def api_filters():
    try:
        userdata.set_filters(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"saved": True})


@main_bp.route("/api/summary")
@login_required
def api_summary():
    position = userdata.prefs()["position"]
    month = bids.pick_month(request.args.get("month"))
    if month is None:
        return jsonify({"month": None, "position": position, "has_average": False})
    average = bids.blocking_averages(month).get(position) if position else None
    first, last = bids.month_bounds(month)
    keys = userdata.selected_keys()
    result = summary.compute(bids.pairing_details(keys), keys, first, last, userdata.pay_settings(), average,
                             catalog.load_monthly()[0]["target_margin"])
    result.update(position=position, has_average=average is not None)
    return jsonify(result)


@main_bp.route("/vac")
@login_required
def vac_page():
    types = catalog.load_vacation()[0]["types"]
    return render_template("vac.html", types=types)


@main_bp.route("/api/vac")
@login_required
def api_vac():
    return jsonify({"days": userdata.vac_days(), "types": catalog.load_vacation()[0]["types"]})


@main_bp.route("/api/vac", methods=["POST"])
@login_required
def api_vac_set():
    """{day, type}: an empty type removes the day."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Invalid request."}), 400
    code = body.get("type") or None
    if code is not None and code not in [t["code"] for t in catalog.load_vacation()[0]["types"]]:
        return jsonify({"error": "Unknown vacation type."}), 400
    try:
        userdata.set_vac([body.get("day")], code)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"saved": True})
