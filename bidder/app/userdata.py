"""Per-user data in users/<username>/<username>_bid.db (tables defined in schema.yml): trip selection, OFF days, pay settings.

Selections are keyed by trip key (trip ID + date), not by row, so they survive a purge or a new import.
OFF days (days the user does not want to work) are stored by date. Pay settings feed the average pay of the Pairings tab.
"""
import re
from datetime import datetime, timezone

from . import schema
from .db import current_username, user_connect

SELECTION = schema.table("selection")
OFF_DAYS = schema.table("off_days")
PAY = schema.table("pay_settings")

MAX_SELECTION = 5000
MAX_OFF_DAYS = 400
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
KEY_RE = re.compile(r"[A-Za-z0-9_.:|-]{1,80}")
PAY_KEYS = ["hourly_rate", "tax_percent", "exchange_rate"]
PAY_LIMITS = {"hourly_rate": (0, 10000, "Hourly rate"), "tax_percent": (0, 100, "Tax rate"),
              "exchange_rate": (0.01, 100, "Exchange rate")}


def init_user_db(username):
    conn = user_connect(username)
    try:
        for table in (SELECTION, OFF_DAYS, PAY):
            conn.execute(table.create_sql())
        conn.commit()
    finally:
        conn.close()


def selected_keys(username=None):
    conn = user_connect(username or current_username())
    try:
        return [r[0] for r in conn.execute(
            f"SELECT {SELECTION.n('trip_key')} FROM {SELECTION.name} ORDER BY {SELECTION.n('added_at')}, {SELECTION.n('trip_key')}")]
    finally:
        conn.close()


def set_selected(trip_key, selected, username=None):
    if not isinstance(trip_key, str) or not KEY_RE.fullmatch(trip_key):
        raise ValueError("Invalid trip key.")
    conn = user_connect(username or current_username())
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
    conn = user_connect(username or current_username())
    try:
        return [r[0] for r in conn.execute(f"SELECT {OFF_DAYS.n('day')} FROM {OFF_DAYS.name} ORDER BY {OFF_DAYS.n('day')}")]
    finally:
        conn.close()


def set_off_day(day, off, username=None):
    if not isinstance(day, str) or not DAY_RE.fullmatch(day):
        raise ValueError("Invalid date.")
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Invalid date.") from None
    conn = user_connect(username or current_username())
    try:
        if off:
            if conn.execute(f"SELECT COUNT(*) FROM {OFF_DAYS.name}").fetchone()[0] >= MAX_OFF_DAYS:
                raise ValueError("OFF day limit reached.")
            conn.execute(f"INSERT OR IGNORE INTO {OFF_DAYS.name} ({OFF_DAYS.n('day')}) VALUES (?)", (day,))
        else:
            conn.execute(f"DELETE FROM {OFF_DAYS.name} WHERE {OFF_DAYS.n('day')}=?", (day,))
        conn.commit()
    finally:
        conn.close()


def pay_settings(username=None):
    """{'hourly_rate', 'tax_percent', 'exchange_rate'}; a value is None until the user sets it."""
    conn = user_connect(username or current_username())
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
    conn = user_connect(username or current_username())
    try:
        conn.execute(f"INSERT OR REPLACE INTO {PAY.name} ({PAY.names(['id'] + PAY_KEYS)}) VALUES (1, ?, ?, ?)", values)
        conn.commit()
    finally:
        conn.close()
