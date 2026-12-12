"""Catalog of the importable fields and the shared YAML configuration (appdata/fields.yml).

The data tab is a flat table with one row per leg. Every row carries the data of its trip, its day and its
duty period. The YAML file chooses which of these fields are imported and shown, their display names and their order.
Internal columns used by the filters and the selection panel are always stored (see bids.py).
"""
import json
import os
import re
from pathlib import Path

import yaml
from flask import current_app

MAX_YAML_BYTES = 256 * 1024

# (field, default label, kind, note) ; kinds: text, longtext, int, duration (minutes), bool
CATALOG = [
    ("trip_id", "Trip", "text", ""),
    ("trip_start", "Start date", "text", "operating date of this occurrence of the trip"),
    ("trip_end", "End date", "text", "calculated"),
    ("trip_dow", "Weekday", "text", "weekday of the start date"),
    ("trip_pattern", "Operating days", "text", "pattern of the trip header (e.g. ____5__)"),
    ("trip_crew", "Crew", "text", ""),
    ("trip_effective", "Effective period", "text", ""),
    ("trip_days", "Days", "int", "calculated"),
    ("trip_legs", "Legs", "int", "calculated"),
    ("trip_route", "Route", "text", "calculated"),
    ("trip_block", "Trip flight time", "duration", "total flight time"),
    ("trip_duty", "Trip duty", "duration", "total duty time"),
    ("trip_credit", "Trip credit", "duration", ""),
    ("trip_fat", "Trip fatigue units", "duration", ""),
    ("trip_tafb", "TAFB", "duration", "calculated: report of the first day to the end of the last duty"),
    ("trip_meals_us", "Meals US", "decimal", ""),
    ("trip_meals_cad", "Meals CAD", "decimal", ""),
    ("trip_exceptions", "Exceptions", "text", ""),
    ("day_number", "Day", "int", ""),
    ("day_label", "Day X/Y", "text", "calculated"),
    ("duty_report", "Duty report", "text", "local time"),
    ("duty_end", "Duty end", "text", "local time"),
    ("duty_pre", "Pre-duty", "duration", ""),
    ("duty_block", "Duty flight time", "duration", ""),
    ("duty_post", "Post-duty", "duration", ""),
    ("duty_time", "Duty time", "duration", ""),
    ("duty_credit", "Duty credit", "duration", ""),
    ("duty_credit_type", "Credit type", "text", ""),
    ("duty_fat", "Duty fatigue units", "duration", ""),
    ("duty_hotel", "Hotel after this duty", "text", ""),
    ("duty_layover", "Layover", "duration", ""),
    ("duty_rest", "Rest", "duration", ""),
    ("leg_seq", "Leg", "int", "calculated"),
    ("leg_date", "Leg date", "text", "calculated"),
    ("leg_dow", "Leg weekday", "text", "calculated"),
    ("leg_flight", "Flight", "text", ""),
    ("leg_deadhead", "Deadhead", "bool", "flight code starting with a prefix of pairings.deadhead_prefixes"),
    ("leg_from", "From", "text", ""),
    ("leg_to", "To", "text", ""),
    ("leg_dep", "Departure", "text", "local time"),
    ("leg_arr", "Arrival", "text", "local time"),
    ("leg_block", "Leg block", "duration", ""),
    ("leg_ground", "Ground time", "duration", ""),
    ("leg_credit", "Leg credit", "duration", ""),
    ("leg_aircraft", "Aircraft", "text", ""),
    ("leg_crew", "Leg crew", "text", ""),
    ("leg_text", "Leg text", "text", "the original leg line"),
    ("trip_text", "Trip text", "longtext", "the original trip text"),
]
KNOWN = {k: (label, kind, note) for k, label, kind, note in CATALOG}

HEADER = """# bidder: fields imported and shown in the data tab (one row per leg).
#
# fields: an ordered list. Each item has:
#   field : identifier of the field (full list on this page, under "Available fields")
#   label : display name in the table (optional)
#
# The list order is the column order.
# A field that is not in the list is not imported: after adding a field, import the PDF again to fill it.
#
# monthly: options of the monthly table (home page). Optional.
#   band    : trip fields shown in each band, joined by a space (trip_* fields only, see "Available fields")
#   details : how a trip opens when clicked: popup or panel
# A field shown in a band must also be listed in fields (otherwise it is not imported and nothing is shown).
#
# pairings: options of the Pairings tab and of the import. Optional.
#   details           : how a pairing opens when clicked: popup or panel
#   deadhead_prefixes : a flight whose code starts with one of these prefixes is a deadhead (applied at import)
"""

MONTHLY_DEFAULT = {"band": ["trip_id"], "details": "popup"}
BAND_FIELDS = [k for k, _l, kind, _n in CATALOG if k.startswith("trip_") and kind != "longtext"]
DETAILS_MODES = ("popup", "panel")
PAIRINGS_DEFAULT = {"details": "popup", "deadhead_prefixes": ["AC_", "QK_"]}
PREFIX_RE = re.compile(r"[A-Za-z0-9_]{1,20}")


def default_yaml():
    out = [HEADER, "fields:"]
    for key, label, _kind, _note in CATALOG:
        out.append(f"  - field: {key}")
        out.append(f"    label: {json.dumps(label, ensure_ascii=False)}")
    out.append("")
    out.append("monthly:")
    out.append("  band:")
    for key in MONTHLY_DEFAULT["band"]:
        out.append(f"    - {key}")
    out.append(f"  details: {MONTHLY_DEFAULT['details']}")
    out.append("")
    out.append("pairings:")
    out.append(f"  details: {PAIRINGS_DEFAULT['details']}")
    out.append("  deadhead_prefixes:")
    for prefix in PAIRINGS_DEFAULT["deadhead_prefixes"]:
        out.append(f"    - {prefix}")
    out.append("")
    return "\n".join(out)


def _default_cfg():
    return [dict(field=k, label=l, kind=kd) for k, l, kd, _ in CATALOG]


def _check_no_anchors(text):
    for event in yaml.parse(text):
        if getattr(event, "anchor", None):
            raise ValueError("YAML anchors and aliases are not allowed.")


def _parse_monthly(raw):
    """Return (options of the monthly table, errors)."""
    if raw is None:
        return dict(MONTHLY_DEFAULT), []
    if not isinstance(raw, dict) or set(raw) - {"band", "details"}:
        return None, ["monthly: a mapping with the keys band and details is expected."]
    errors = []
    band = raw.get("band", MONTHLY_DEFAULT["band"])
    if isinstance(band, str):
        band = [band]
    if not isinstance(band, list) or not band:
        errors.append("monthly.band: a list of at least one field is expected.")
    else:
        for key in band:
            if key not in BAND_FIELDS:
                errors.append(f"monthly.band: '{key}' is not a trip field that can be shown in a band.")
    details = raw.get("details", MONTHLY_DEFAULT["details"])
    if details not in DETAILS_MODES:
        errors.append("monthly.details: popup or panel expected.")
    return (None, errors) if errors else ({"band": list(band), "details": details}, [])


def _parse_pairings(raw):
    """Return (options of the Pairings tab and of the import, errors)."""
    if raw is None:
        return dict(PAIRINGS_DEFAULT), []
    if not isinstance(raw, dict) or set(raw) - {"details", "deadhead_prefixes"}:
        return None, ["pairings: a mapping with the keys details and deadhead_prefixes is expected."]
    errors = []
    details = raw.get("details", PAIRINGS_DEFAULT["details"])
    if details not in DETAILS_MODES:
        errors.append("pairings.details: popup or panel expected.")
    prefixes = raw.get("deadhead_prefixes", PAIRINGS_DEFAULT["deadhead_prefixes"])
    if isinstance(prefixes, str):
        prefixes = [prefixes]
    if not isinstance(prefixes, list) or not all(isinstance(p, str) and PREFIX_RE.fullmatch(p) for p in prefixes):
        errors.append("pairings.deadhead_prefixes: a list of flight code prefixes (letters, digits, underscore) is expected.")
    return (None, errors) if errors else ({"details": details, "deadhead_prefixes": list(prefixes)}, [])


def parse_config(text):
    """Return (configuration, errors)."""
    if len(text.encode("utf-8")) > MAX_YAML_BYTES:
        return None, [f"The file is too large (limit {MAX_YAML_BYTES // 1024} KB)."]
    try:
        _check_no_anchors(text)
        data = yaml.safe_load(text) if text.strip() else {}
    except (yaml.YAMLError, ValueError) as exc:
        return None, [f"Invalid YAML: {exc}"]
    if data is None:
        data = {}
    if not isinstance(data, dict) or set(data) - {"fields", "monthly", "pairings"}:
        return None, ["The root must be a mapping with the keys fields and, optionally, monthly and pairings."]
    _monthly, monthly_errors = _parse_monthly(data.get("monthly"))
    _pairings, pairings_errors = _parse_pairings(data.get("pairings"))
    monthly_errors = monthly_errors + pairings_errors
    items = data.get("fields")
    if items is None:
        return (None, monthly_errors) if monthly_errors else (_default_cfg(), [])
    if not isinstance(items, list) or not items:
        return None, ["fields: a list of at least one field is expected."]
    errors, seen, out = [], set(), []
    for i, item in enumerate(items, 1):
        if isinstance(item, str):
            key, label = item, None
        elif isinstance(item, dict):
            extra = set(item) - {"field", "label"}
            if extra:
                errors.append(f"#{i}: unknown keys {sorted(extra)} (expected: field, label).")
                continue
            key, label = item.get("field"), item.get("label")
        else:
            errors.append(f"#{i}: invalid item.")
            continue
        if key not in KNOWN:
            errors.append(f"#{i}: unknown field '{key}'.")
            continue
        if key in seen:
            errors.append(f"#{i}: field '{key}' appears twice.")
            continue
        seen.add(key)
        label = str(label).strip()[:80] if label is not None else ""
        out.append(dict(field=key, label=label or KNOWN[key][0], kind=KNOWN[key][1]))
    errors += monthly_errors
    return (None, errors) if errors else (out, [])


def config_path():
    return Path(current_app.config["APPDATA_DIR"]) / "fields.yml"


def read_yaml_text():
    try:
        return config_path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return default_yaml()


def write_yaml_text(text):
    path = config_path()
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def ensure_config():
    if not config_path().exists():
        write_yaml_text(default_yaml())


def load_config():
    """Return (list of fields, error message or None). An invalid file falls back to the defaults."""
    cfg, errors = parse_config(read_yaml_text())
    if errors:
        return _default_cfg(), " ".join(errors)
    return cfg, None


def load_monthly():
    """Return (options of the monthly table, error message or None). An invalid file falls back to the defaults."""
    text = read_yaml_text()
    cfg, errors = parse_config(text)
    if errors:
        return dict(MONTHLY_DEFAULT), " ".join(errors)
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return dict(MONTHLY_DEFAULT), "Invalid YAML."
    monthly, _errors = _parse_monthly(data.get("monthly"))
    return monthly, None


def load_pairings():
    """Return (options of the Pairings tab and of the import, error message or None). Invalid file: defaults."""
    text = read_yaml_text()
    cfg, errors = parse_config(text)
    if errors:
        return dict(PAIRINGS_DEFAULT), " ".join(errors)
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return dict(PAIRINGS_DEFAULT), "Invalid YAML."
    pairings, _errors = _parse_pairings(data.get("pairings"))
    return pairings, None
