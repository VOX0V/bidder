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
from . import schema

# Fields offered in fields.yml: the columns of bid_rows that have a label (defined in schema.yml).
CATALOG = [(c.key, c.label, c.kind, c.note) for c in schema.table("bid_rows").columns if c.label]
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
#   target_margin : hours either side of the blocking average that make the target range (Target line of the monthly table)
# A field shown in a band must also be listed in fields (otherwise it is not imported and nothing is shown).
#
# pairings: options of the Pairings tab and of the import. Optional.
#   details           : how a pairing opens when clicked: popup or panel
#   deadhead_prefixes : a flight whose code starts with one of these prefixes is a deadhead (applied at import)
#   group_labels      : separator text above each group of pairings, by number of days (1, 2, 3...)
#   highlight_color   : color of a highlighted pairing in the Monthly view (#rrggbb)
#   pay_scale         : optional, per pay value (credit, duty, day, tafb): red and green = the amounts shown in red and in green
#                       (colors in between are interpolated). Without it, the lowest and the highest of the pairings shown are used.
#                       Example:  pay_scale: { credit: { red: 80, green: 140 } }
#
# vacation: types of the Vac tab. Optional.
#   types : list of { code, color (#rrggbb), credit (hours, optional; not used by any calculation yet) }
"""

MONTHLY_DEFAULT = {"band": ["trip_id"], "details": "popup", "target_margin": 2.5}
BAND_FIELDS = [k for k, _l, kind, _n in CATALOG if k.startswith("trip_") and kind != "longtext"]
DETAILS_MODES = ("popup", "panel")
GROUP_NAMES = {1: "Single day", 2: "Two days", 3: "Three days", 4: "Four days", 5: "Five days", 6: "Six days", 7: "Seven days"}
PAIRINGS_DEFAULT = {"details": "popup", "deadhead_prefixes": ["AC_", "QK_"], "highlight_color": "#ffd54a",
                    "group_labels": {n: f"{name} pairing" for n, name in GROUP_NAMES.items()}, "pay_scale": {}}
PAY_VALUES = ("credit", "duty", "day", "tafb")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
PREFIX_RE = re.compile(r"[A-Za-z0-9_]{1,20}")


# Vacation types of the Vac tab. credit (hours) is reserved: not used by any calculation yet.
VACATION_DEFAULT = {"types": [{"code": c, "color": color, "credit": None} for c, color in (
    ("PDO", "#ff9800"), ("GDO", "#d7b3ff"), ("VAC", "#90ee90"), ("FAM", "#ff9800"), ("SDO", "#ff9ecb"), ("STT", "#90ee90"))]}
RESERVED_DAY_CODES = ("ON", "OFF")
VAC_CODE_RE = re.compile(r"[A-Za-z0-9_]{1,10}")


def _parse_vacation(raw):
    """Return (vacation options, errors)."""
    if raw is None:
        return {"types": [dict(t) for t in VACATION_DEFAULT["types"]]}, []
    error = ["vacation.types: a list of {code, color, credit} is expected (code: 10 characters at most, color like #ff9800, "
             "credit: optional number of hours)."]
    if not isinstance(raw, dict) or set(raw) - {"types"} or not isinstance(raw.get("types"), list) or not raw["types"]:
        return None, error
    types, seen = [], set()
    for item in raw["types"]:
        if not isinstance(item, dict) or set(item) - {"code", "color", "credit"}:
            return None, error
        code, color, credit = item.get("code"), item.get("color", "#ff9800"), item.get("credit")
        if not isinstance(code, str) or not VAC_CODE_RE.fullmatch(code) or code in seen or code.upper() in RESERVED_DAY_CODES \
                or not isinstance(color, str) or not COLOR_RE.fullmatch(color) \
                or (credit is not None and (not _number(credit) or not 0 <= credit <= 1000)):
            return None, error
        seen.add(code)
        types.append({"code": code, "color": color, "credit": credit})
    types += [dict(t) for t in VACATION_DEFAULT["types"] if t["code"] not in seen]   # the day buttons need all of them
    return {"types": types}, []


def load_vacation():
    """Return (vacation options, error message or None). An invalid file falls back to the defaults."""
    text = read_yaml_text()
    _cfg, errors = parse_config(text)
    if errors:
        return _parse_vacation(None)[0], " ".join(errors)
    data = yaml.safe_load(text) or {}
    return _parse_vacation(data.get("vacation"))[0], None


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
    out.append(f"  target_margin: {MONTHLY_DEFAULT['target_margin']}")
    out.append("")
    out.append("pairings:")
    out.append(f"  details: {PAIRINGS_DEFAULT['details']}")
    out.append("  deadhead_prefixes:")
    for prefix in PAIRINGS_DEFAULT["deadhead_prefixes"]:
        out.append(f"    - {prefix}")
    out.append(f"  highlight_color: \"{PAIRINGS_DEFAULT['highlight_color']}\"")
    out.append("  group_labels:")
    for n, label in PAIRINGS_DEFAULT["group_labels"].items():
        out.append(f"    {n}: {json.dumps(label, ensure_ascii=False)}")
    out.append("")
    out.append("vacation:")
    out.append("  types:")
    for item in VACATION_DEFAULT["types"]:
        out.append(f"    - {{ code: {item['code']}, color: \"{item['color']}\", credit: null }}")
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
    if not isinstance(raw, dict) or set(raw) - set(MONTHLY_DEFAULT):
        return None, [f"monthly: a mapping with the keys {', '.join(MONTHLY_DEFAULT)} is expected."]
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
    margin = raw.get("target_margin", MONTHLY_DEFAULT["target_margin"])
    if not _number(margin) or not 0 < margin <= 24:
        errors.append("monthly.target_margin: a number of hours between 0 and 24 is expected.")
    return (None, errors) if errors else ({"band": list(band), "details": details, "target_margin": margin}, [])


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _parse_pairings(raw):
    """Return (options of the Pairings tab and of the import, errors)."""
    if raw is None:
        return {k: (dict(v) if isinstance(v, dict) else v) for k, v in PAIRINGS_DEFAULT.items()}, []
    if not isinstance(raw, dict) or set(raw) - set(PAIRINGS_DEFAULT):
        return None, [f"pairings: a mapping with the keys {', '.join(PAIRINGS_DEFAULT)} is expected."]
    errors = []
    details = raw.get("details", PAIRINGS_DEFAULT["details"])
    if details not in DETAILS_MODES:
        errors.append("pairings.details: popup or panel expected.")
    prefixes = raw.get("deadhead_prefixes", PAIRINGS_DEFAULT["deadhead_prefixes"])
    if isinstance(prefixes, str):
        prefixes = [prefixes]
    if not isinstance(prefixes, list) or not all(isinstance(p, str) and PREFIX_RE.fullmatch(p) for p in prefixes):
        errors.append("pairings.deadhead_prefixes: a list of flight code prefixes (letters, digits, underscore) is expected.")
    color = raw.get("highlight_color", PAIRINGS_DEFAULT["highlight_color"])
    if not isinstance(color, str) or not COLOR_RE.fullmatch(color):
        errors.append("pairings.highlight_color: a color like #ffd54a is expected.")
    labels = raw.get("group_labels", PAIRINGS_DEFAULT["group_labels"])
    if not isinstance(labels, dict) or not all(isinstance(k, int) and 1 <= k <= 99 and isinstance(v, str) and 0 < len(v.strip()) <= 60
                                               for k, v in labels.items()):
        errors.append("pairings.group_labels: a mapping from a number of days to a text (60 characters at most) is expected.")
    scale = raw.get("pay_scale", {})
    if scale is None:
        scale = {}
    if not isinstance(scale, dict) or set(scale) - set(PAY_VALUES):
        errors.append(f"pairings.pay_scale: a mapping with the keys {', '.join(PAY_VALUES)} is expected.")
    else:
        for key, item in scale.items():
            if not isinstance(item, dict) or set(item) - {"red", "green"} or not all(_number(v) for v in item.values()) \
                    or ("red" in item) != ("green" in item) or item.get("red") == item.get("green") and "red" in item:
                errors.append(f"pairings.pay_scale.{key}: red and green, two different numbers, are expected.")
    if errors:
        return None, errors
    return {"details": details, "deadhead_prefixes": list(prefixes), "highlight_color": color,
            "group_labels": {int(k): v.strip() for k, v in labels.items()}, "pay_scale": scale}, []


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
    if not isinstance(data, dict) or set(data) - {"fields", "monthly", "pairings", "vacation"}:
        return None, ["The root must be a mapping with the keys fields and, optionally, monthly, pairings and vacation."]
    _monthly, monthly_errors = _parse_monthly(data.get("monthly"))
    _pairings, pairings_errors = _parse_pairings(data.get("pairings"))
    monthly_errors = monthly_errors + pairings_errors + _parse_vacation(data.get("vacation"))[1]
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
        return _parse_pairings(None)[0], " ".join(errors)
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return _parse_pairings(None)[0], "Invalid YAML."
    pairings, _errors = _parse_pairings(data.get("pairings"))
    return pairings, None
