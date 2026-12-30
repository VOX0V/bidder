"""Per-user data in users/<username>/<username>_bid.db (tables defined in schema.yml): trip selection, OFF days, pay settings.

Selections are keyed by trip key (trip ID + date), not by row, so they survive a purge or a new import.
OFF days (days the user does not want to work) are stored by date. Pay settings feed the average pay of the Pairings tab.
"""
import json
import re
from datetime import date, datetime, timedelta, timezone

from . import schema
from .pdf_import import POSITIONS
from .db import current_username, user_connect

SELECTION = schema.table("selection")
OFF_DAYS = schema.table("off_days")
PAY = schema.table("pay_settings")
PREFS = schema.table("user_prefs")
MARKS = schema.table("pairing_marks")
VAC = schema.table("vac_days")
FILTERS = schema.table("user_filters")
TABLES = (SELECTION, OFF_DAYS, PAY, PREFS, MARKS, FILTERS, VAC)

MAX_SELECTION = 5000
MAX_OFF_DAYS = 400
MAX_MARKS = 5000
MAX_VAC_DAYS = 2000
MAX_PERIOD = 366
MONTH_RE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
MARK_VALUES = ("hide", "highlight")
PAIRING_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,32}")
GAP_RE = re.compile(r"(\d{1,2}):([0-5]\d)")
MAX_GAP = 72 * 60
FILTER_KEY_RE = re.compile(r"[a-z_]{1,30}")
MAX_FILTERS = 30
MAX_FILTER_TEXT = 40
PREF_KEYS = ["min_gap", "position"]
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
KEY_RE = re.compile(r"[A-Za-z0-9_.:|-]{1,80}")
PAY_KEYS = ["hourly_rate", "tax_percent", "exchange_rate"]
PAY_LIMITS = {"hourly_rate": (0, 10000, "Hourly rate"), "tax_percent": (0, 100, "Tax rate"),
              "exchange_rate": (0.01, 100, "Exchange rate")}


def _open(username):
    """Connection to the personal database; creates any missing table first (no re-login needed after an update)."""
    conn = user_connect(username)
    for table in TABLES:
        conn.execute(table.create_sql())
    conn.commit()
    return conn


def init_user_db(username):
    _open(username).close()


def selected_keys(username=None):
    conn = _open(username or current_username())
    try:
        return [r[0] for r in conn.execute(
            f"SELECT {SELECTION.n('trip_key')} FROM {SELECTION.name} ORDER BY {SELECTION.n('added_at')}, {SELECTION.n('trip_key')}")]
    finally:
        conn.close()


def set_selected(trip_key, selected, username=None):
    if not isinstance(trip_key, str) or not KEY_RE.fullmatch(trip_key):
        raise ValueError("Invalid trip key.")
    conn = _open(username or current_username())
    try:
        if selected:
            if conn.execute(f"SELECT COUNT(*) FROM {SELECTION.name}").fetchone()[0] >= MAX_SELECTION:
                raise ValueError("Selection limit reached.")
            conn.execute(f"INSERT OR IGNORE INTO {SELECTION.name} ({SELECTION.names(['trip_key', 'added_at'])}) VALUES (?, ?)",
                         (trip_key, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        else:
            conn.execute(f"DELETE FROM {SELECTION.name} WHERE {SELECTION.n('trip_key')}=?", (trip_key,))
        conn.commit()
    finally:
        conn.close()


def off_days(username=None):
    conn = _open(username or current_username())
    try:
        return [r[0] for r in conn.execute(f"SELECT {OFF_DAYS.n('day')} FROM {OFF_DAYS.name} ORDER BY {OFF_DAYS.n('day')}")]
    finally:
        conn.close()


def pay_settings(username=None):
    """{'hourly_rate', 'tax_percent', 'exchange_rate'}; a value is None until the user sets it."""
    conn = _open(username or current_username())
    try:
        row = conn.execute(f"SELECT {PAY.select(PAY_KEYS)} FROM {PAY.name} WHERE {PAY.n('id')}=1").fetchone()
    finally:
        conn.close()
    return dict(row) if row else {k: None for k in PAY_KEYS}


def _number(raw, key):
    low, high, label = PAY_LIMITS[key]
    raw = (raw or "").strip().replace(",", ".")
    if raw == "":
        return None
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{label}: a number is expected.") from None
    if not (low <= value <= high):
        raise ValueError(f"{label}: a value between {low} and {high} is expected.")
    return value


def set_pay_settings(raw, username=None):
    """raw: dict of the form values (strings). An empty value clears the setting."""
    values = [_number(raw.get(k), k) for k in PAY_KEYS]
    conn = _open(username or current_username())
    try:
        conn.execute(f"INSERT OR REPLACE INTO {PAY.name} ({PAY.names(['id'] + PAY_KEYS)}) VALUES (1, ?, ?, ?)", values)
        conn.commit()
    finally:
        conn.close()


def marks(username=None):
    """{'YYYY-MM|pairing_id': 'hide' | 'highlight'}: a mark applies to one bid month only."""
    conn = _open(username or current_username())
    try:
        return {f"{r[0]}|{r[1]}": r[2] for r in conn.execute(f"SELECT {MARKS.names(['month', 'pairing_id', 'mark'])} FROM {MARKS.name}")}
    finally:
        conn.close()


def set_mark(pairing_id, month, mark, username=None):
    """mark: 'hide', 'highlight' or 'none' (clears the mark) for the pairing in one bid month."""
    if not isinstance(pairing_id, str) or not PAIRING_ID_RE.fullmatch(pairing_id):
        raise ValueError("Invalid pairing id.")
    if not isinstance(month, str) or not MONTH_RE.fullmatch(month):
        raise ValueError("Invalid month.")
    if mark not in MARK_VALUES + ("none",):
        raise ValueError("Invalid mark.")
    conn = _open(username or current_username())
    try:
        conn.execute(f"DELETE FROM {MARKS.name} WHERE {MARKS.n('month')}=? AND {MARKS.n('pairing_id')}=?", (month, pairing_id))
        if mark != "none":
            if conn.execute(f"SELECT COUNT(*) FROM {MARKS.name}").fetchone()[0] >= MAX_MARKS:
                raise ValueError("Mark limit reached.")
            conn.execute(f"INSERT INTO {MARKS.name} ({MARKS.names(['month', 'pairing_id', 'mark'])}) VALUES (?, ?, ?)",
                         (month, pairing_id, mark))
        conn.commit()
    finally:
        conn.close()


def prefs(username=None):
    """{'min_gap': minutes or None, 'position': 'CA' / 'FO' or None}."""
    conn = _open(username or current_username())
    try:
        row = conn.execute(f"SELECT {PREFS.select(PREF_KEYS)} FROM {PREFS.name} WHERE {PREFS.n('id')}=1").fetchone()
    finally:
        conn.close()
    return dict(row) if row else {k: None for k in PREF_KEYS}


def gap_text(minutes):
    return "" if minutes is None else f"{minutes // 60}:{minutes % 60:02d}"


def set_prefs(raw, username=None):
    """raw: dict of the form values. min_gap: 'HH:MM' (e.g. 11:30); position: CA or FO. An empty value clears the setting."""
    gap = (raw.get("min_gap") or "").strip()
    value = None
    if gap:
        m = GAP_RE.fullmatch(gap)
        if not m:
            raise ValueError("Minimum time between pairings: use the format HH:MM (e.g. 11:30).")
        value = int(m.group(1)) * 60 + int(m.group(2))
        if not 0 < value <= MAX_GAP:
            raise ValueError(f"Minimum time between pairings: a value between 0:01 and {gap_text(MAX_GAP)} is expected.")
    position = (raw.get("position") or "").strip().upper() or None
    if position is not None and position not in POSITIONS:
        raise ValueError(f"Position: {' or '.join(POSITIONS)} is expected.")
    conn = _open(username or current_username())
    try:
        conn.execute(f"INSERT OR REPLACE INTO {PREFS.name} ({PREFS.names(['id'] + PREF_KEYS)}) VALUES (1, ?, ?)", (value, position))
        conn.commit()
    finally:
        conn.close()


def filters(username=None):
    """Values of the Filters bar shared by Pairings and Monthly: {name: text or bool}."""
    conn = _open(username or current_username())
    try:
        row = conn.execute(f"SELECT {FILTERS.n('data')} FROM {FILTERS.name} WHERE {FILTERS.n('id')}=1").fetchone()
    finally:
        conn.close()
    try:
        data = json.loads(row[0]) if row and row[0] else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def set_filters(values, username=None):
    if not isinstance(values, dict) or len(values) > MAX_FILTERS:
        raise ValueError("Invalid filters.")
    for key, value in values.items():
        if not isinstance(key, str) or not FILTER_KEY_RE.fullmatch(key):
            raise ValueError("Invalid filters.")
        if not isinstance(value, bool) and not (isinstance(value, str) and len(value) <= MAX_FILTER_TEXT):
            raise ValueError("Invalid filters.")
    conn = _open(username or current_username())
    try:
        conn.execute(f"INSERT OR REPLACE INTO {FILTERS.name} ({FILTERS.names(['id', 'data'])}) VALUES (1, ?)",
                     (json.dumps(values, separators=(",", ":")),))
        conn.commit()
    finally:
        conn.close()


def vac_days(username=None):
    """{'YYYY-MM-DD': vacation type code}, in date order."""
    conn = _open(username or current_username())
    try:
        return {r[0]: r[1] for r in conn.execute(
            f"SELECT {VAC.n('day')}, {VAC.n('type')} FROM {VAC.name} ORDER BY {VAC.n('day')}")}
    finally:
        conn.close()


def period(first, last):
    """Every day from first to last (YYYY-MM-DD, both included); last empty = one day."""
    days = []
    for text in (first, last or first):
        if not isinstance(text, str) or not DAY_RE.fullmatch(text):
            raise ValueError("Invalid date.")
        try:
            days.append(date.fromisoformat(text))
        except ValueError:
            raise ValueError("Invalid date.") from None
    start, end = sorted(days)
    if (end - start).days >= MAX_PERIOD:
        raise ValueError("The period is too long.")
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def set_days(days, code, username=None):
    """Gives a list of days one type: 'OFF', 'ON', a vacation code, or None (normal day)."""
    conn = _open(username or current_username())
    try:
        for day in days:
            conn.execute(f"DELETE FROM {OFF_DAYS.name} WHERE {OFF_DAYS.n('day')}=?", (day,))
            conn.execute(f"DELETE FROM {VAC.name} WHERE {VAC.n('day')}=?", (day,))
            if code == "OFF":
                conn.execute(f"INSERT INTO {OFF_DAYS.name} ({OFF_DAYS.n('day')}) VALUES (?)", (day,))
            elif code is not None:
                conn.execute(f"INSERT INTO {VAC.name} ({VAC.names(['day', 'type'])}) VALUES (?, ?)", (day, code))
        for table, limit in ((OFF_DAYS, MAX_OFF_DAYS), (VAC, MAX_VAC_DAYS)):
            if conn.execute(f"SELECT COUNT(*) FROM {table.name}").fetchone()[0] > limit:
                conn.rollback()
                raise ValueError("Day limit reached.")
        conn.commit()
    finally:
        conn.close()
