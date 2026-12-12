"""Per-user data: the trip selection, stored in users/<username>/<username>_bid.db.

Selections are keyed by trip key (trip ID + date), not by row, so they survive a purge or a new import.
OFF days (days the user does not want to work) are stored in the same database, keyed by date.
"""
import re
from datetime import datetime, timezone

from .db import current_username, user_connect

MAX_SELECTION = 5000
MAX_OFF_DAYS = 400
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
KEY_RE = re.compile(r"[A-Za-z0-9_.:|-]{1,80}")


def _ensure_off_days(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS off_days (day TEXT PRIMARY KEY)")


def init_user_db(username):
    conn = user_connect(username)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS selection (trip_key TEXT PRIMARY KEY, added_at TEXT NOT NULL)")
        _ensure_off_days(conn)
        conn.commit()
    finally:
        conn.close()


def selected_keys(username=None):
    conn = user_connect(username or current_username())
    try:
        return [r[0] for r in conn.execute("SELECT trip_key FROM selection ORDER BY added_at, trip_key")]
    finally:
        conn.close()


def set_selected(trip_key, selected, username=None):
    if not isinstance(trip_key, str) or not KEY_RE.fullmatch(trip_key):
        raise ValueError("Invalid trip key.")
    conn = user_connect(username or current_username())
    try:
        if selected:
            if conn.execute("SELECT COUNT(*) FROM selection").fetchone()[0] >= MAX_SELECTION:
                raise ValueError("Selection limit reached.")
            conn.execute("INSERT OR IGNORE INTO selection (trip_key, added_at) VALUES (?, ?)",
                         (trip_key, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        else:
            conn.execute("DELETE FROM selection WHERE trip_key=?", (trip_key,))
        conn.commit()
    finally:
        conn.close()


def off_days(username=None):
    conn = user_connect(username or current_username())
    try:
        _ensure_off_days(conn)
        return [r[0] for r in conn.execute("SELECT day FROM off_days ORDER BY day")]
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
        _ensure_off_days(conn)
        if off:
            if conn.execute("SELECT COUNT(*) FROM off_days").fetchone()[0] >= MAX_OFF_DAYS:
                raise ValueError("OFF day limit reached.")
            conn.execute("INSERT OR IGNORE INTO off_days (day) VALUES (?)", (day,))
        else:
            conn.execute("DELETE FROM off_days WHERE day=?", (day,))
        conn.commit()
    finally:
        conn.close()
