"""Schedule suggestion of the Monthly view, driven by the rules of appdata/suggest.yml.

The engine is independent of the web layer and of the database: it receives the trips, the selection, the OFF days, the marks and
the target, and returns the pairings to add. To add a rule, write one function and register it in CONSTRAINTS or PRIORITIES;
the YAML file then lists it by name.
"""
import datetime as dt
from pathlib import Path

import yaml
from flask import current_app

EPOCH = dt.datetime(1970, 1, 1)
MAX_YAML_BYTES = 64 * 1024


def _minutes(text):
    return (dt.datetime.strptime(text, "%Y-%m-%dT%H:%M") - EPOCH).total_seconds() / 60


def _days(trip):
    start = dt.date.fromisoformat(trip["trip_start"])
    return {(start + dt.timedelta(days=d)).isoformat() for d in range(max(1, trip.get("trip_days") or 1))}


# A constraint tells whether a trip may be proposed; ctx holds off_days, marks, gap (minutes) and chosen (trips already kept).
def not_off_day(trip, ctx):
    return not (trip["days"] & ctx["off_days"])


def not_hidden(trip, ctx):
    return ctx["marks"].get(trip["trip_id"]) != "hide"


def respect_gap(trip, ctx):
    gap = ctx["gap"]
    return all(not (trip["ws"] < s["we"] + gap and s["ws"] < trip["we"] + gap) for s in ctx["chosen"])


# A priority gives the sort key of a trip (smaller = tried first).
def highlighted(trip, ctx):
    return 0 if ctx["marks"].get(trip["trip_id"]) == "highlight" else 1


def earliest(trip, ctx):
    return trip["ws"]


def latest(trip, ctx):
    return -trip["ws"]


def highest_credit(trip, ctx):
    return -trip["trip_credit"]


def lowest_credit(trip, ctx):
    return trip["trip_credit"]


CONSTRAINTS = {f.__name__: f for f in (not_off_day, not_hidden, respect_gap)}
PRIORITIES = {f.__name__: f for f in (highlighted, earliest, latest, highest_credit, lowest_credit)}
RULES_DEFAULT = {"constraints": ["not_off_day", "not_hidden", "respect_gap"], "priorities": ["highlighted", "earliest"],
                 "stay_in_target": True}


def default_yaml():
    return f"""# bidder: rules of the Suggest button (Monthly view).
#
# The suggestion keeps your selected pairings, then adds pairings one by one until the total credit enters the target range.
#
# constraints    : a pairing must satisfy all of them to be proposed.
#                  Available: {', '.join(CONSTRAINTS)}
#                  not_off_day = no day on your OFF days; not_hidden = not marked Hide;
#                  respect_gap = keeps the minimum time between pairings (My account) with every kept pairing
# priorities     : order in which the pairings are tried, the first rule counting most.
#                  Available: {', '.join(PRIORITIES)}
# stay_in_target : true = never add a pairing that would take the total above the top of the target range

constraints:
{chr(10).join('  - ' + c for c in RULES_DEFAULT['constraints'])}
priorities:
{chr(10).join('  - ' + c for c in RULES_DEFAULT['priorities'])}
stay_in_target: true
"""


def config_path():
    return Path(current_app.config["APPDATA_DIR"]) / "suggest.yml"


def ensure_config():
    path = config_path()
    if not path.exists():
        path.write_text(default_yaml(), encoding="utf-8")


def _check(raw):
    if not isinstance(raw, dict) or set(raw) - set(RULES_DEFAULT):
        return None, [f"A mapping with the keys {', '.join(RULES_DEFAULT)} is expected."]
    errors = []
    rules = {}
    for key, registry in (("constraints", CONSTRAINTS), ("priorities", PRIORITIES)):
        names = raw.get(key, RULES_DEFAULT[key])
        if not isinstance(names, list) or any(n not in registry for n in names):
            errors.append(f"{key}: a list of names among {', '.join(registry)} is expected.")
        else:
            rules[key] = list(names)
    stay = raw.get("stay_in_target", RULES_DEFAULT["stay_in_target"])
    if not isinstance(stay, bool):
        errors.append("stay_in_target: true or false is expected.")
    rules["stay_in_target"] = stay
    return (None, errors) if errors else (rules, [])


def load_rules():
    """Return (rules, error message or None). A missing or invalid file falls back to the defaults."""
    try:
        text = config_path().read_text(encoding="utf-8")
        if len(text.encode("utf-8")) > MAX_YAML_BYTES:
            raise ValueError("The file is too large.")
        rules, errors = _check(yaml.safe_load(text) or {})
    except FileNotFoundError:
        return dict(RULES_DEFAULT), None
    except (yaml.YAMLError, ValueError) as exc:
        return dict(RULES_DEFAULT), f"suggest.yml: {exc}"
    if errors:
        return dict(RULES_DEFAULT), "suggest.yml: " + " ".join(errors)
    return rules, None


def compute(trips, selected, off_days, marks, gap, low, high, rules):
    """Pairings to add so that the total credit (minutes) of the selection enters [low, high].

    trips: the trips of the monthly payload (trip_key, trip_id, trip_start, trip_days, trip_credit, win_start, win_end).
    Returns {'add': [trip_key], 'total', 'low', 'high', 'in_range', 'message'}.
    """
    selected = set(selected)
    items = []
    for t in trips:
        item = dict(t, days=_days(t) if t.get("trip_start") else set())
        item["ws"] = _minutes(t["win_start"]) if t.get("win_start") and t.get("win_end") else None
        item["we"] = _minutes(t["win_end"]) if item["ws"] is not None else None
        items.append(item)
    chosen = [t for t in items if t["trip_key"] in selected and t["ws"] is not None]
    total = sum(t["trip_credit"] or 0 for t in items if t["trip_key"] in selected)
    ctx = {"off_days": set(off_days), "marks": marks, "gap": gap or 0, "chosen": chosen}
    result = {"add": [], "total": total, "low": low, "high": high, "message": ""}
    if total >= low:
        result["in_range"] = total <= high
        result["message"] = "The selection is already in the target range." if total <= high else "The selection is already above the target range."
        return result
    checks = [CONSTRAINTS[n] for n in rules["constraints"]]
    keys = [PRIORITIES[n] for n in rules["priorities"]]
    candidates = [t for t in items if t["trip_key"] not in selected and t["ws"] is not None and t["trip_credit"]]
    candidates.sort(key=lambda t: tuple(k(t, ctx) for k in keys))
    for t in candidates:
        if total >= low:
            break
        if rules["stay_in_target"] and total + t["trip_credit"] > high:
            continue
        if all(check(t, ctx) for check in checks):
            result["add"].append(t["trip_key"])
            total += t["trip_credit"]
            chosen.append(t)
    result["total"] = total
    result["in_range"] = low <= total <= high
    if not result["add"]:
        result["message"] = "No pairing fits the rules."
    return result
