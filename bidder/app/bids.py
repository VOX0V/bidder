"""Shared bid data (appdata/db/bid.db): import of a bid package PDF into one flat table, purge, reading.

Table bid_rows: one row per leg and per operating date of the trip. Each row carries its trip, day and duty-period data (see catalog.py).
Internal columns (trip_key, t_*) are always stored: the filters and the selection panel rely on them.
"""
import json
import re

from . import catalog
from .db import bid_connect
from .pdf_import import parse_pdf
from .seclog import utc_iso

INTERNAL = [("trip_key", "TEXT"), ("t_id", "TEXT"), ("t_start", "TEXT"), ("t_end", "TEXT"), ("t_dow", "TEXT"),
            ("t_days", "INTEGER"), ("t_credit_min", "INTEGER"), ("t_block_min", "INTEGER"), ("t_duty_min", "INTEGER"),
            ("t_dests", "TEXT"), ("t_airports", "TEXT"), ("t_layover", "INTEGER"), ("t_usa", "INTEGER")]
SQLTYPE = {"text": "TEXT", "longtext": "TEXT", "int": "INTEGER", "duration": "INTEGER", "bool": "INTEGER", "decimal": "REAL"}
SUMMARY_COLUMNS = "trip_key, t_id, t_start, t_end, t_dow, t_days, t_credit_min, t_block_min, t_duty_min, t_dests, t_layover, t_usa"
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def init_bid_db():
    cols = ["id INTEGER PRIMARY KEY AUTOINCREMENT"] + [f"{k} {t}" for k, t in INTERNAL]
    cols += [f"{k} {SQLTYPE[kind]}" for k, _l, kind, _n in catalog.CATALOG]
    conn = bid_connect()
    try:
        conn.execute(f"CREATE TABLE IF NOT EXISTS bid_rows ({', '.join(cols)})")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bid_rows_trip ON bid_rows(trip_key)")
        conn.execute("""CREATE TABLE IF NOT EXISTS pairings (
            t_id TEXT PRIMARY KEY, seq INTEGER NOT NULL, summary TEXT NOT NULL, detail TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS uploads (
            id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT, uploaded_at TEXT NOT NULL, username TEXT,
            trips INTEGER, rows INTEGER)""")
        conn.commit()
    finally:
        conn.close()


def _text(value):
    return _CTRL.sub(" ", value).strip() if isinstance(value, str) else value


def import_pdf(data, filename, username):
    """Replace the shared data with the content of a bid package PDF. Returns (trips, rows, notes)."""
    prefixes = catalog.load_pairings()[0]["deadhead_prefixes"]
    parsed = parse_pdf(data, filename, prefixes)
    if not parsed["rows"]:
        raise ValueError("No trip found in this file; the existing data is kept.")
    cfg, _ = catalog.load_config()
    keep = {f["field"] for f in cfg}
    columns = [k for k, _t in INTERNAL] + [k for k, _l, _kd, _n in catalog.CATALOG]
    rows = [tuple(row.get(c) if (c in keep or c not in catalog.KNOWN) else None for c in columns)
            for row in parsed["rows"]]
    trips = len({row["trip_key"] for row in parsed["rows"]})
    conn = bid_connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM bid_rows")
        conn.execute("DELETE FROM pairings")
        conn.executemany("INSERT OR REPLACE INTO pairings (t_id, seq, summary, detail) VALUES (?,?,?,?)",
                         [(s["id"], i, json.dumps(s), json.dumps(d)) for i, (s, d) in enumerate(parsed["pairings"])])
        conn.executemany(f"INSERT INTO bid_rows ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})", rows)
        conn.execute("INSERT INTO uploads (filename, uploaded_at, username, trips, rows) VALUES (?,?,?,?,?)",
                     (_text(filename)[:120] if filename else None, utc_iso(), username, trips, len(rows)))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return trips, len(rows), parsed["notes"]


def purge():
    """Delete every imported row. The upload history is kept."""
    conn = bid_connect()
    try:
        conn.execute("DELETE FROM bid_rows")
        conn.execute("DELETE FROM pairings")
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
LEG_FIELDS = ["day_number", "leg_date", "leg_flight", "leg_deadhead", "leg_from", "leg_to", "leg_dep", "leg_arr", "leg_block",
              "leg_ground", "leg_credit"]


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


def pairings_payload():
    """Every pairing (summary only) in the order of the PDF, for the Pairings tab."""
    options, error = catalog.load_pairings()
    conn = bid_connect()
    try:
        rows = conn.execute("SELECT summary FROM pairings ORDER BY seq").fetchall()
        last = conn.execute("SELECT filename, uploaded_at FROM uploads ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    return {"pairings": [json.loads(r["summary"]) for r in rows], "details": options["details"], "config_error": error,
            "last_upload": dict(last) if last else None}


def pairing_detail(t_id):
    """Full detail of one pairing (duties, legs, original text). None if unknown."""
    conn = bid_connect()
    try:
        row = conn.execute("SELECT detail FROM pairings WHERE t_id=?", (t_id,)).fetchone()
    finally:
        conn.close()
    return json.loads(row["detail"]) if row else None
