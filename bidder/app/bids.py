"""Shared bid data (appdata/db/bid.db): import of a bid package PDF, purge, reading.

Tables and columns are defined in schema.yml; this module refers to columns by key and never hard-codes a column name.
bid_rows: one row per leg and per operating date of the trip, carrying its trip, day and duty-period data (see catalog.py).
pairings: one row per trip (card and details of the Pairings tab). uploads: import history.
"""
import datetime as dt
import json
import re
from collections import Counter

from . import catalog, schema
from .db import bid_connect
from .pdf_import import parse_pdf
from .seclog import utc_iso

ROWS = schema.table("bid_rows")
PAIRINGS = schema.table("pairings")
UPLOADS = schema.table("uploads")
TARGETS = schema.table("bid_targets")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")

# Columns every screen relies on (filters, selection panel, monthly table): stored at every import.
SUMMARY_KEYS = ["trip_key", "trip_id", "trip_start", "trip_end", "trip_days", "trip_credit", "trip_tafb",
                "trip_duty", "trip_destinations", "trip_layover", "trip_usa"]
MONTHLY_KEYS = ["trip_key", "trip_id", "trip_start", "trip_end", "trip_days", "trip_credit", "trip_duty",
                "trip_airports", "trip_layover", "trip_usa"]
TRIP_FIELDS = [c.key for c in ROWS.columns if c.label and c.key.startswith("trip_")]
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
    """Add a bid package PDF to the shared data, replacing the data of the same month only.
    Returns (month, trips, rows, notes)."""
    prefixes = catalog.load_pairings()[0]["deadhead_prefixes"]
    parsed = parse_pdf(data, filename, prefixes)
    if not parsed["rows"]:
        raise ValueError("No trip found in this file; the existing data is kept.")
    # the month of the package is the month of most operating dates (a few may spill into the next one)
    month = Counter(row["trip_start"][:7] for row in parsed["rows"]).most_common(1)[0][0]
    for row in parsed["rows"]:
        row["bid_month"] = month
    cfg, _ = catalog.load_config()
    listed = {f["field"] for f in cfg}
    stored = [c for c in ROWS.columns if not c.primary_key]
    rows = [tuple(_text(row.get(c.key)) if (c.always or not c.label or c.key in listed) else None for c in stored)
            for row in parsed["rows"]]
    trips = len({row["trip_key"] for row in parsed["rows"]})
    pairing_keys = ["pairing_id", "sequence", "summary", "detail", "bid_month"]
    unique = {s["id"]: (i, s, d) for i, (s, d) in enumerate(parsed["pairings"])}
    upload_keys = ["filename", "uploaded_at", "username", "trips", "rows"]
    conn = bid_connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        for table in (ROWS, PAIRINGS, TARGETS):
            conn.execute(f"DELETE FROM {table.name} WHERE {table.n('bid_month')}=?", (month,))
        conn.executemany(f"INSERT INTO {TARGETS.name} ({TARGETS.names(['position', 'blocking_avg', 'bid_month'])}) VALUES (?,?,?)",
                         [(pos, avg, month) for pos, avg in sorted(parsed["targets"].items())])
        conn.executemany(f"INSERT INTO {PAIRINGS.name} ({PAIRINGS.names(pairing_keys)}) VALUES (?,?,?,?,?)",
                         [(pid, i, json.dumps(s), json.dumps(d), month) for pid, (i, s, d) in unique.items()])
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
    return month, trips, len(rows), parsed["notes"]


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


def months():
    """Imported bid months ("YYYY-MM"), oldest first."""
    conn = bid_connect()
    try:
        col = ROWS.n("bid_month")
        return [r[0] for r in conn.execute(f"SELECT DISTINCT {col} FROM {ROWS.name} WHERE {col} IS NOT NULL ORDER BY {col}")]
    finally:
        conn.close()


def month_label(month):
    return dt.date.fromisoformat(month + "-01").strftime("%B %Y")


def pick_month(wanted=None):
    """wanted if it is imported; else the first imported month not in the past, else the latest one; None without data."""
    found = months()
    if wanted in found:
        return wanted
    today = dt.date.today().strftime("%Y-%m")
    return next((m for m in found if m >= today), found[-1] if found else None)


def month_bounds(month):
    """(first day, last day) of a "YYYY-MM" month: the period of the monthly calculations."""
    first = dt.date.fromisoformat(month + "-01")
    return first, (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def pairing_details(keys):
    """{trip key: full detail (duties and legs) of its pairing in the bid month of the trip}."""
    keys, found, cache = list(keys), {}, {}
    conn = bid_connect()
    try:
        for key in keys:
            row = conn.execute(f"SELECT {ROWS.n('bid_month')} FROM {ROWS.name} WHERE {ROWS.n('trip_key')}=? LIMIT 1",
                               (key,)).fetchone()
            if not row:
                continue
            ident = (key.partition("|")[0], row[0])
            if ident not in cache:
                detail = conn.execute(f"SELECT {PAIRINGS.n('detail')} FROM {PAIRINGS.name} WHERE {PAIRINGS.n('pairing_id')}=? "
                                      f"AND {PAIRINGS.n('bid_month')}=?", ident).fetchone()
                cache[ident] = json.loads(detail[0]) if detail else None
            found[key] = cache[ident]
    finally:
        conn.close()
    return found


def blocking_averages(month):
    """{position: blocking average in hours} of one bid month."""
    conn = bid_connect()
    try:
        return {r[0]: r[1] for r in conn.execute(
            f"SELECT {TARGETS.n('position')}, {TARGETS.n('blocking_avg')} FROM {TARGETS.name} "
            f"WHERE {TARGETS.n('bid_month')}=?", (month,))}
    finally:
        conn.close()


def data_payload():
    cfg, error = catalog.load_config()
    keys = list(dict.fromkeys(["id", "trip_key", "trip_credit", "trip_duty", "trip_days", "trip_layover",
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
    keys = list(dict.fromkeys(MONTHLY_KEYS + band + ["bid_month"]))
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
        trip["month"] = r["bid_month"]
        trip["label"] = " ".join(x for x in parts if x) or r["trip_id"] or ""
        trip["win_start"], trip["win_end"] = windows.get(r["trip_key"], (None, None))
        trips.append(trip)
    return {"trips": trips, "details": monthly["details"], "highlight_color": catalog.load_pairings()[0]["highlight_color"],
            "config_error": error, "last_upload": last}


def trip_detail(trip_key):
    """Summary and legs of one trip, for the popup of the monthly table. None if unknown."""
    cfg, _error = catalog.load_config()
    labels = {f["field"]: f["label"] for f in cfg}
    keys = list(dict.fromkeys(["trip_id", "trip_start"] + TRIP_FIELDS + LEG_FIELDS))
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
            "legs": [[row[i] for i in used] for row in legs]}


def pairings_payload():
    """Every pairing (summary only) in the order of the PDF, for the Pairings tab."""
    options, error = catalog.load_pairings()
    conn = bid_connect()
    try:
        rows = conn.execute(f"SELECT {PAIRINGS.n('summary')} AS summary, {PAIRINGS.n('bid_month')} AS month FROM {PAIRINGS.name} "
                            f"ORDER BY {PAIRINGS.n('bid_month')}, {PAIRINGS.n('sequence')}").fetchall()
        last = _last_upload(conn)
    finally:
        conn.close()
    return {"pairings": [dict(json.loads(r["summary"]), month=r["month"]) for r in rows], "details": options["details"],
            "group_labels": options["group_labels"], "pay_scale": options["pay_scale"],
            "highlight_color": options["highlight_color"],
            "config_error": error, "last_upload": last}


def pairing_detail(pairing_id, month):
    """Full detail of one pairing (duties and legs) of a bid month. None if unknown."""
    conn = bid_connect()
    try:
        row = conn.execute(f"SELECT {PAIRINGS.n('detail')} AS detail FROM {PAIRINGS.name} "
                           f"WHERE {PAIRINGS.n('pairing_id')}=? AND {PAIRINGS.n('bid_month')}=?", (pairing_id, month)).fetchone()
    finally:
        conn.close()
    return json.loads(row["detail"]) if row else None
