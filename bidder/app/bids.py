"""Shared bid data (appdata/db/bid.db): import of a .bbv file into one flat table, purge, reading.

Table bid_rows: one row per leg. Each row carries its trip, day and duty-period data (see catalog.py).
Internal columns (trip_key, t_*) are always stored: the filters and the selection panel rely on them.
"""
import re

from . import catalog
from .db import bid_connect
from .parser import hm, parse_bbv
from .seclog import utc_iso

INTERNAL = [("trip_key", "TEXT"), ("t_id", "TEXT"), ("t_start", "TEXT"), ("t_end", "TEXT"), ("t_dow", "TEXT"),
            ("t_days", "INTEGER"), ("t_credit_min", "INTEGER"), ("t_block_min", "INTEGER"), ("t_duty_min", "INTEGER"),
            ("t_dests", "TEXT"), ("t_airports", "TEXT"), ("t_layover", "INTEGER"), ("t_usa", "INTEGER")]
SQLTYPE = {"text": "TEXT", "longtext": "TEXT", "int": "INTEGER", "duration": "INTEGER", "bool": "INTEGER"}
SUMMARY_COLUMNS = "trip_key, t_id, t_start, t_end, t_dow, t_days, t_credit_min, t_block_min, t_duty_min, t_dests, t_layover, t_usa"
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def init_bid_db():
    cols = ["id INTEGER PRIMARY KEY AUTOINCREMENT"] + [f"{k} {t}" for k, t in INTERNAL]
    cols += [f"{k} {SQLTYPE[kind]}" for k, _l, kind, _n in catalog.CATALOG]
    conn = bid_connect()
    try:
        conn.execute(f"CREATE TABLE IF NOT EXISTS bid_rows ({', '.join(cols)})")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bid_rows_trip ON bid_rows(trip_key)")
        conn.execute("""CREATE TABLE IF NOT EXISTS uploads (
            id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT, uploaded_at TEXT NOT NULL, username TEXT,
            base_fleet TEXT, trips INTEGER, rows INTEGER)""")
        conn.commit()
    finally:
        conn.close()


def _text(value):
    return _CTRL.sub(" ", value).strip() if isinstance(value, str) else value


def flatten(trip):
    """One dict per leg (plus one per trip or duty period that has no leg, so that nothing is dropped)."""
    legs, duties, days = trip["legs"], trip["duties"], trip["days"]
    first_from = legs[0]["dep_airport"] if legs else None
    airports, dests = [], []
    for leg in legs:
        for code in (leg["dep_airport"], leg["arr_airport"]):
            if code not in airports:
                airports.append(code)
            if code != first_from and code not in dests:
                dests.append(code)
    route = "-".join([first_from] + [l["arr_airport"] for l in legs]) if legs else None
    trip_key = f"{trip['pid']}|{trip['op_start'] or trip['header_dates']}"
    has_hotel = any(d.get("info") for d in duties) or any(d.get("hotel") or d.get("lo_airport") for d in days.values()) \
        or bool(trip["hotel_orphans"])
    notes = " ".join(x for x in [_text(trip.get("notes")), "; ".join(trip["hotel_orphans"]) or None] if x) or None
    internal = dict(trip_key=trip_key, t_id=trip["pid"], t_start=trip["op_start"], t_end=trip["op_end"], t_dow=trip["dow"],
                    t_days=len({l["day"] for l in legs}), t_credit_min=hm(trip.get("credit")),
                    t_block_min=hm(trip.get("block")), t_duty_min=hm(trip.get("duty")), t_dests=" ".join(dests),
                    t_airports=" ".join(airports), t_layover=1 if has_hotel else 0, t_usa=1 if trip["usa"] else 0)
    common = dict(trip_id=trip["pid"], trip_start=trip["op_start"], trip_end=trip["op_end"], trip_dow=trip["dow"],
                  trip_kind=trip["kind"], trip_crew=" ".join(trip["crew"]) or None, trip_report=trip["report"],
                  trip_days=internal["t_days"], trip_legs=len(legs), trip_route=route,
                  trip_block=hm(trip.get("block")), trip_credit=hm(trip.get("credit")), trip_tafb=hm(trip.get("tafb")),
                  trip_fat=hm(trip.get("fat")), trip_duty=hm(trip.get("duty")),
                  trip_longest_break=trip.get("longest_break"), trip_usa=1 if trip["usa"] else 0, trip_notes=notes,
                  trip_dow_flags=trip["dow_flags"], trip_text=trip["raw_text"])

    def duty_fields(idx):
        d = duties[idx] if idx is not None and idx < len(duties) else {}
        return dict(duty_report=d.get("report"), duty_end=d.get("end"), duty_info=d.get("info"))

    def day_fields(day):
        d = days.get(day, {})
        return dict(day_number=day, day_block=hm(d.get("block")), day_credit=hm(d.get("credit")),
                    day_value_3=hm(d.get("value3")), day_duty=hm(d.get("duty")), day_layover_airport=d.get("lo_airport"),
                    day_layover_time=hm(d.get("lo_time")), day_hotel=d.get("hotel"))

    empty_leg = dict(leg_seq=None, leg_flight=None, leg_deadhead=None, leg_from=None, leg_to=None, leg_dep=None,
                     leg_arr=None, leg_block=None, leg_text=None)
    empty_day = day_fields(None)
    rows = []
    for seq, leg in enumerate(legs, 1):
        rows.append({**internal, **common, **day_fields(leg["day"]), **duty_fields(leg["duty_idx"]),
                     **dict(leg_seq=seq, leg_flight=leg["flight"], leg_deadhead=1 if leg["deadhead"] else 0,
                            leg_from=leg["dep_airport"], leg_to=leg["arr_airport"], leg_dep=leg["dep_time"],
                            leg_arr=leg["arr_time"], leg_block=hm(leg["block"]), leg_text=leg["text"])})
    used = {l["duty_idx"] for l in legs}
    for idx in range(len(duties)):
        if idx not in used:
            rows.append({**internal, **common, **empty_day, **duty_fields(idx), **empty_leg})
    if not rows:
        rows.append({**internal, **common, **empty_day, **duty_fields(None), **empty_leg})
    return rows


def import_bbv(data, filename, username):
    """Replace the shared data with the content of a .bbv file. Returns (trips, rows)."""
    parsed = parse_bbv(data)
    if not parsed["trips"]:
        raise ValueError("No trip found in this file; the existing data is kept.")
    cfg, _ = catalog.load_config()
    keep = {f["field"] for f in cfg}
    columns = [k for k, _t in INTERNAL] + [k for k, _l, _kd, _n in catalog.CATALOG]
    rows = []
    for trip in parsed["trips"]:
        for row in flatten(trip):
            rows.append(tuple(row[c] if (c in keep or c not in catalog.KNOWN) else None for c in columns))
    conn = bid_connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM bid_rows")
        conn.executemany(f"INSERT INTO bid_rows ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})", rows)
        conn.execute("INSERT INTO uploads (filename, uploaded_at, username, base_fleet, trips, rows) VALUES (?,?,?,?,?,?)",
                     (_text(filename)[:120] if filename else None, utc_iso(), username, parsed["header"]["base_fleet"],
                      len(parsed["trips"]), len(rows)))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return len(parsed["trips"]), len(rows)


def purge():
    """Delete every imported row. The upload history is kept."""
    conn = bid_connect()
    try:
        conn.execute("DELETE FROM bid_rows")
        conn.commit()
    finally:
        conn.close()


def data_payload():
    cfg, error = catalog.load_config()
    internal = ["id", "trip_key", "t_credit_min", "t_duty_min", "t_days", "t_dow", "t_layover", "t_usa", "t_airports"]
    cols = ", ".join(internal + [f["field"] for f in cfg])
    conn = bid_connect()
    try:
        rows = [dict(r) for r in conn.execute(f"SELECT {cols} FROM bid_rows ORDER BY id")]
        last = conn.execute("SELECT filename, uploaded_at FROM uploads ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    return {"columns": cfg, "rows": rows, "config_error": error,
            "last_upload": dict(last) if last else None}


def trip_summaries():
    """{trip_key: summary} for every trip currently in the data."""
    conn = bid_connect()
    try:
        return {r["trip_key"]: dict(r) for r in conn.execute(f"SELECT {SUMMARY_COLUMNS} FROM bid_rows GROUP BY trip_key ORDER BY MIN(id)")}
    finally:
        conn.close()


def recent_uploads(limit=10):
    conn = bid_connect()
    try:
        return conn.execute("SELECT * FROM uploads ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()


def row_count():
    conn = bid_connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM bid_rows").fetchone()[0]
    finally:
        conn.close()


def _fmt(value, kind):
    """Display text of a stored value."""
    if value is None or value == "":
        return ""
    if kind == "duration":
        return f"{value // 60}:{value % 60:02d}"
    if kind == "bool":
        return "\u2713" if value else ""
    return str(value)


def monthly_payload():
    """One entry per trip for the monthly table. The band text follows monthly.band in fields.yml."""
    monthly, error = catalog.load_monthly()
    band = list(dict.fromkeys(monthly["band"]))                     # validated against the catalog: safe in SQL
    cols = ", ".join(["trip_key", "t_id", "t_start", "t_end", "t_dow", "t_days", "t_credit_min", "t_duty_min",
                      "t_airports", "t_layover", "t_usa"] + band)
    conn = bid_connect()
    try:
        rows = conn.execute(f"SELECT {cols} FROM bid_rows WHERE id IN (SELECT MIN(id) FROM bid_rows GROUP BY trip_key) "
                            "ORDER BY id").fetchall()
        last = conn.execute("SELECT filename, uploaded_at FROM uploads ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    trips = []
    for r in rows:
        parts = [_fmt(r[f], catalog.KNOWN[f][1]) for f in monthly["band"]]
        trip = {k: r[k] for k in ("trip_key", "t_id", "t_start", "t_end", "t_dow", "t_days", "t_credit_min",
                                  "t_duty_min", "t_airports", "t_layover", "t_usa")}
        trip["label"] = " ".join(x for x in parts if x) or r["t_id"] or ""
        trips.append(trip)
    return {"trips": trips, "details": monthly["details"], "config_error": error,
            "last_upload": dict(last) if last else None}


TRIP_FIELDS = [k for k, _l, _kind, _n in catalog.CATALOG if k.startswith("trip_") and k != "trip_text"]
LEG_FIELDS = ["day_number", "leg_flight", "leg_deadhead", "leg_from", "leg_to", "leg_dep", "leg_arr", "leg_block"]


def trip_detail(trip_key):
    """Summary, legs and original text of one trip, for the popup of the monthly table. None if unknown."""
    cfg, _error = catalog.load_config()
    labels = {f["field"]: f["label"] for f in cfg}
    cols = ", ".join(["t_id", "t_start"] + TRIP_FIELDS + LEG_FIELDS + ["trip_text"])
    conn = bid_connect()
    try:
        rows = conn.execute(f"SELECT {cols} FROM bid_rows WHERE trip_key=? ORDER BY id", (trip_key,)).fetchall()
    finally:
        conn.close()
    if not rows:
        return None
    first = rows[0]
    summary = []
    for key in TRIP_FIELDS:
        text = _fmt(first[key], catalog.KNOWN[key][1])
        if text:
            summary.append({"label": labels.get(key, catalog.KNOWN[key][0]), "value": text})
    legs = [[_fmt(r[k], catalog.KNOWN[k][1]) for k in LEG_FIELDS] for r in rows if any(_fmt(r[k], "text") for k in LEG_FIELDS)]
    used = [i for i, k in enumerate(LEG_FIELDS) if any(row[i] for row in legs)]
    return {"title": " \u00b7 ".join(x for x in (first["t_id"], first["t_start"]) if x),
            "summary": summary,
            "columns": [labels.get(LEG_FIELDS[i], catalog.KNOWN[LEG_FIELDS[i]][0]) for i in used],
            "legs": [[row[i] for i in used] for row in legs],
            "text": _CTRL_KEEP_NL.sub(" ", first["trip_text"] or "")}


_CTRL_KEEP_NL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
