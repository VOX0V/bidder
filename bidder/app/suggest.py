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
    """Calendar days covered by a trip, as day numbers."""
    start = dt.date.fromisoformat(trip["trip_start"]).toordinal()
    return set(range(start, start + max(1, trip.get("trip_days") or 1)))


# A constraint tells whether a trip may be proposed. ctx holds: off_days, marks, gap (minutes), chosen (trips already kept),
# worked (day numbers covered by the kept trips) and max_consecutive_days.
def not_off_day(trip, ctx):
    return not (trip["days"] & ctx["off_days"])


def not_hidden(trip, ctx):
    return ctx["marks"].get(trip["trip_id"]) != "hide"


def respect_gap(trip, ctx):
    gap = ctx["gap"]
    return all(not (trip["ws"] < s["we"] + gap and s["ws"] < trip["we"] + gap) for s in ctx["chosen"])


def max_consecutive_days(trip, ctx):
    """No run of worked calendar days (one free day ends a run) may be longer than the limit once the trip is added."""
    worked = ctx["worked"] | trip["days"]
    for day in trip["days"]:
        run, x = 1, day - 1
        while x in worked:
            run, x = run + 1, x - 1
        x = day + 1
        while x in worked:
            run, x = run + 1, x + 1
        if run > ctx["max_consecutive_days"]:
            return False
    return True


# A priority gives the sort key of a trip (smaller = tried first); it is computed again after each pairing added.
def highlighted(trip, ctx):
    return 0 if ctx["marks"].get(trip["trip_id"]) == "highlight" else 1


def spread(trip, ctx):
    """The farther (in days) from the pairings already kept, the sooner: spreads the suggestions over the month."""
    if not ctx["worked"]:
        return 0
    return -min(abs(d - w) for d in trip["days"] for w in ctx["worked"])


def earliest(trip, ctx):
    return trip["ws"]


def latest(trip, ctx):
    return -trip["ws"]


def highest_credit(trip, ctx):
    return -trip["trip_credit"]


def lowest_credit(trip, ctx):
    return trip["trip_credit"]


CONSTRAINTS = {f.__name__: f for f in (not_off_day, not_hidden, respect_gap, max_consecutive_days)}
PRIORITIES = {f.__name__: f for f in (highlighted, spread, earliest, latest, highest_credit, lowest_credit)}
RULES_DEFAULT = {"constraints": ["not_off_day", "not_hidden", "respect_gap", "max_consecutive_days"],
                 "priorities": ["highlighted", "spread", "earliest"], "max_consecutive_days": 5, "stay_in_target": True}


def default_yaml():
    return f"""# bidder: rules of the Suggest button (Monthly view).
#
# The suggestion keeps your selected pairings, then adds pairings one by one until the total credit enters the target range.
#
# constraints    : a pairing must satisfy all of them to be proposed.
#                  Available: {', '.join(CONSTRAINTS)}
#                  not_off_day = no day on your OFF days; not_hidden = not marked Hide;
#                  respect_gap = keeps the minimum time between pairings (My account) with every kept pairing;
#                  max_consecutive_days = no run of worked days longer than the value below (one free day ends a run)
# priorities     : order in which the pairings are tried, the first rule counting most.
#                  Available: {', '.join(PRIORITIES)}
#                  spread = farthest from the pairings already kept first, to spread them over the month
# max_consecutive_days : the limit used by the constraint of the same name; every calendar day covered by a pairing counts
# stay_in_target : true = never add a pairing that would take the total above the top of the target range

constraints:
{chr(10).join('  - ' + c for c in RULES_DEFAULT['constraints'])}
priorities:
{chr(10).join('  - ' + c for c in RULES_DEFAULT['priorities'])}
max_consecutive_days: {RULES_DEFAULT['max_consecutive_days']}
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
    limit = raw.get("max_consecutive_days", RULES_DEFAULT["max_consecutive_days"])
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 31:
        errors.append("max_consecutive_days: a whole number between 1 and 31 is expected.")
    rules["max_consecutive_days"] = limit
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
    kept = [t for t in items if t["trip_key"] in selected]
    total = sum(t["trip_credit"] or 0 for t in kept)
    ctx = {"off_days": {dt.date.fromisoformat(d).toordinal() for d in off_days}, "marks": marks, "gap": gap or 0,
           "chosen": [t for t in kept if t["ws"] is not None], "worked": set().union(*[t["days"] for t in kept]) if kept else set(),
           "max_consecutive_days": rules["max_consecutive_days"]}
    result = {"add": [], "total": total, "low": low, "high": high, "message": ""}
    if total >= low:
        result["in_range"] = total <= high
        result["message"] = "The selection is already in the target range." if total <= high else "The selection is already above the target range."
        return result
    checks = [CONSTRAINTS[n] for n in rules["constraints"]]
    keys = [PRIORITIES[n] for n in rules["priorities"]]
    remaining = [t for t in items if t["trip_key"] not in selected and t["ws"] is not None and t["trip_credit"]]
    while total < low:
        feasible = [t for t in remaining if not (rules["stay_in_target"] and total + t["trip_credit"] > high)
                    and all(check(t, ctx) for check in checks)]
        if not feasible:
            break
        best = min(feasible, key=lambda t: tuple(k(t, ctx) for k in keys))
        result["add"].append(best["trip_key"])
        total += best["trip_credit"]
        ctx["chosen"].append(best)
        ctx["worked"] |= best["days"]
        remaining.remove(best)
    result["total"] = total
    result["in_range"] = low <= total <= high
    if not result["add"]:
        result["message"] = "No pairing fits the rules."
    return result
