"""Shared bid data (appdata/db/bid.db): import of a bid package PDF, purge, reading.

Tables and columns are defined in schema.yml; this module refers to columns by key and never hard-codes a column name.
bid_rows: one row per leg and per operating date of the trip, carrying its trip, day and duty-period data (see catalog.py).
pairings: one row per trip (card and details of the Pairings tab). uploads: import history.
"""
import datetime as dt
import json
import re

from . import catalog, schema
from .db import bid_connect
from .pdf_import import parse_pdf
from .seclog import utc_iso

ROWS = schema.table("bid_rows")
PAIRINGS = schema.table("pairings")
UPLOADS = schema.table("uploads")
TARGETS = schema.table("bid_targets")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_CTRL_KEEP_NL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")

# Columns every screen relies on (filters, selection panel, monthly table): stored at every import.
SUMMARY_KEYS = ["trip_key", "trip_id", "trip_start", "trip_end", "trip_dow", "trip_days", "trip_credit", "trip_tafb",
                "trip_duty", "trip_destinations", "trip_layover", "trip_usa"]
MONTHLY_KEYS = ["trip_key", "trip_id", "trip_start", "trip_end", "trip_dow", "trip_days", "trip_credit", "trip_duty",
                "trip_airports", "trip_layover", "trip_usa"]
TRIP_FIELDS = [c.key for c in ROWS.columns if c.label and c.key.startswith("trip_") and c.key != "trip_text"]
LEG_FIELDS = ["day_number", "leg_date", "leg_flight", "leg_deadhead", "leg_from", "leg_to", "leg_dep", "leg_arr",
              "leg_block", "leg_ground", "leg_credit"]


def init_bid_db():
    conn = bid_connect()
    try:
        for table in (ROWS, PAIRINGS, UPLOADS, TARGETS):
            conn.execute(table.create_sql())
            for sql in table.index_sql():
                conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


def _text(value):
    return _CTRL.sub(" ", value).strip() if isinstance(value, str) else value


def _last_upload(conn):
    row = conn.execute(f"SELECT {UPLOADS.select(['filename', 'uploaded_at'])} FROM {UPLOADS.name} "
                       f"ORDER BY {UPLOADS.n('id')} DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def import_pdf(data, filename, username):
    """Replace the shared data with the content of a bid package PDF. Returns (trips, rows, notes)."""
    prefixes = catalog.load_pairings()[0]["deadhead_prefixes"]
    parsed = parse_pdf(data, filename, prefixes)
    if not parsed["rows"]:
        raise ValueError("No trip found in this file; the existing data is kept.")
    cfg, _ = catalog.load_config()
    listed = {f["field"] for f in cfg}
    stored = [c for c in ROWS.columns if not c.primary_key]
    rows = [tuple(_text(row.get(c.key)) if (c.always or not c.label or c.key in listed) else None for c in stored)
            for row in parsed["rows"]]
    trips = len({row["trip_key"] for row in parsed["rows"]})
    pairing_keys = ["pairing_id", "sequence", "summary", "detail"]
    upload_keys = ["filename", "uploaded_at", "username", "trips", "rows"]
    conn = bid_connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"DELETE FROM {ROWS.name}")
        conn.execute(f"DELETE FROM {PAIRINGS.name}")
        conn.execute(f"DELETE FROM {TARGETS.name}")
        conn.executemany(f"INSERT INTO {TARGETS.name} ({TARGETS.names(['position', 'blocking_avg'])}) VALUES (?,?)",
                         sorted(parsed["targets"].items()))
        conn.executemany(f"INSERT OR REPLACE INTO {PAIRINGS.name} ({PAIRINGS.names(pairing_keys)}) VALUES (?,?,?,?)",
                         [(s["id"], i, json.dumps(s), json.dumps(d)) for i, (s, d) in enumerate(parsed["pairings"])])
        conn.executemany(f"INSERT INTO {ROWS.name} ({ROWS.names([c.key for c in stored])}) "
                         f"VALUES ({','.join('?' * len(stored))})", rows)
        conn.execute(f"INSERT INTO {UPLOADS.name} ({UPLOADS.names(upload_keys)}) VALUES (?,?,?,?,?)",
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
        conn.execute(f"DELETE FROM {ROWS.name}")
        conn.execute(f"DELETE FROM {PAIRINGS.name}")
        conn.execute(f"DELETE FROM {TARGETS.name}")
        conn.commit()
    finally:
        conn.close()


def month_bounds():
    """(first day, last day) of the calendar month of the earliest trip, or None: the period of every monthly calculation."""
    conn = bid_connect()
    try:
        row = conn.execute(f"SELECT MIN({ROWS.n('trip_start')}) FROM {ROWS.name}").fetchone()
    finally:
        conn.close()
    try:
        day = dt.date.fromisoformat(row[0]) if row and row[0] else None
    except ValueError:
        day = None
    if day is None:
        return None
    first = day.replace(day=1)
    return first, (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def pairing_details(ids):
    """{pairing id: full detail (duties and legs)} for the given ids."""
    ids, found = list(ids), {}
    conn = bid_connect()
    try:
        for i in range(0, len(ids), 400):
            chunk = ids[i:i + 400]
            rows = conn.execute(f"SELECT {PAIRINGS.n('pairing_id')} AS id, {PAIRINGS.n('detail')} AS detail FROM {PAIRINGS.name} "
                                f"WHERE {PAIRINGS.n('pairing_id')} IN ({','.join('?' * len(chunk))})", chunk).fetchall()
            found.update({r["id"]: json.loads(r["detail"]) for r in rows})
    finally:
        conn.close()
    return found


def blocking_averages():
    """{position: blocking average in hours}, as read from the last imported PDF."""
    conn = bid_connect()
    try:
        return {r[0]: r[1] for r in conn.execute(f"SELECT {TARGETS.n('position')}, {TARGETS.n('blocking_avg')} FROM {TARGETS.name}")}
    finally:
        conn.close()


def data_payload():
    cfg, error = catalog.load_config()
    keys = list(dict.fromkeys(["id", "trip_key", "trip_credit", "trip_duty", "trip_days", "trip_dow", "trip_layover",
                               "trip_usa", "trip_airports"] + [f["field"] for f in cfg]))
    conn = bid_connect()
    try:
        rows = [dict(r) for r in conn.execute(f"SELECT {ROWS.select(keys)} FROM {ROWS.name} ORDER BY {ROWS.n('id')}")]
        last = _last_upload(conn)
    finally:
        conn.close()
    return {"columns": cfg, "rows": rows, "config_error": error, "last_upload": last}


def trip_summaries():
    """{trip_key: summary} for every trip currently in the data."""
    conn = bid_connect()
    try:
        return {r["trip_key"]: dict(r) for r in conn.execute(
            f"SELECT {ROWS.select(SUMMARY_KEYS)} FROM {ROWS.name} GROUP BY {ROWS.n('trip_key')} ORDER BY MIN({ROWS.n('id')})")}
    finally:
        conn.close()


def recent_uploads(limit=10):
    conn = bid_connect()
    try:
        return conn.execute(f"SELECT {UPLOADS.select([c.key for c in UPLOADS.columns])} FROM {UPLOADS.name} "
                            f"ORDER BY {UPLOADS.n('id')} DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()


def row_count():
    conn = bid_connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {ROWS.name}").fetchone()[0]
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
    band = list(dict.fromkeys(monthly["band"]))                     # validated against the catalog
    keys = list(dict.fromkeys(MONTHLY_KEYS + band))
    id_, key_ = ROWS.n("id"), ROWS.n("trip_key")
    conn = bid_connect()
    try:
        rows = conn.execute(f"SELECT {ROWS.select(keys)} FROM {ROWS.name} WHERE {id_} IN "
                            f"(SELECT MIN({id_}) FROM {ROWS.name} GROUP BY {key_}) ORDER BY {id_}").fetchall()
        windows = {}                                                  # trip_key -> (start, end) as "YYYY-MM-DDTHH:MM"
        for r in conn.execute(f"SELECT {PAIRINGS.n('summary')} AS summary FROM {PAIRINGS.name}"):
            summary = json.loads(r["summary"])
            for day, occ in zip(summary["dates"], summary["occurrences"]):
                if occ.get("start_time") and occ.get("end_time") and occ.get("end_date"):
                    windows[f"{summary['id']}|{day}"] = (f"{occ['start_date']}T{occ['start_time']}", f"{occ['end_date']}T{occ['end_time']}")
        last = _last_upload(conn)
    finally:
        conn.close()
    trips = []
    for r in rows:
        parts = [_fmt(r[f], catalog.KNOWN[f][1]) for f in monthly["band"]]
        trip = {k: r[k] for k in MONTHLY_KEYS}
        trip["label"] = " ".join(x for x in parts if x) or r["trip_id"] or ""
        trip["win_start"], trip["win_end"] = windows.get(r["trip_key"], (None, None))
        trips.append(trip)
    return {"trips": trips, "details": monthly["details"], "highlight_color": catalog.load_pairings()[0]["highlight_color"],
            "month": [d.isoformat() for d in month_bounds() or ()] or None,
            "config_error": error, "last_upload": last}


def trip_detail(trip_key):
    """Summary, legs and original text of one trip, for the popup of the monthly table. None if unknown."""
    cfg, _error = catalog.load_config()
    labels = {f["field"]: f["label"] for f in cfg}
    keys = list(dict.fromkeys(["trip_id", "trip_start"] + TRIP_FIELDS + LEG_FIELDS + ["trip_text"]))
    conn = bid_connect()
    try:
        rows = conn.execute(f"SELECT {ROWS.select(keys)} FROM {ROWS.name} WHERE {ROWS.n('trip_key')}=? "
                            f"ORDER BY {ROWS.n('id')}", (trip_key,)).fetchall()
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
    return {"title": " \u00b7 ".join(x for x in (first["trip_id"], first["trip_start"]) if x),
            "summary": summary,
            "columns": [labels.get(LEG_FIELDS[i], catalog.KNOWN[LEG_FIELDS[i]][0]) for i in used],
            "legs": [[row[i] for i in used] for row in legs],
            "text": _CTRL_KEEP_NL.sub(" ", first["trip_text"] or "")}


def pairings_payload():
    """Every pairing (summary only) in the order of the PDF, for the Pairings tab."""
    options, error = catalog.load_pairings()
    conn = bid_connect()
    try:
        rows = conn.execute(f"SELECT {PAIRINGS.n('summary')} AS summary FROM {PAIRINGS.name} "
                            f"ORDER BY {PAIRINGS.n('sequence')}").fetchall()
        last = _last_upload(conn)
    finally:
        conn.close()
    return {"pairings": [json.loads(r["summary"]) for r in rows], "details": options["details"],
            "group_labels": options["group_labels"], "pay_scale": options["pay_scale"],
            "highlight_color": options["highlight_color"],
            "config_error": error, "last_upload": last}


def pairing_detail(pairing_id):
    """Full detail of one pairing (duties and legs). None if unknown."""
    conn = bid_connect()
    try:
        row = conn.execute(f"SELECT {PAIRINGS.n('detail')} AS detail FROM {PAIRINGS.name} "
                           f"WHERE {PAIRINGS.n('pairing_id')}=?", (pairing_id,)).fetchone()
    finally:
        conn.close()
    return json.loads(row["detail"]) if row else None
