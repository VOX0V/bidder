"""Read-only status API: GET /api/status, served ONLY on the dedicated port 8001 (never on port 8000).

- Disabled by default: STATUS_API=true in .env enables it (otherwise everything answers 404). No token.
- Aggregated data only: no username, no bid content.
- Port separation: on 8001 only this route exists; on 8000 it answers 404 (so it never goes through the
  reverse proxy / tunnel as long as they only point to 8000).
- Result cached for 30 s.
"""
import sqlite3
import time

from flask import Blueprint, Response, current_app, jsonify, request

from . import schema
from .db import accounts_connect, bid_db_path
from .seclog import utc_iso

_UP = schema.table("uploads")

STATUS_PORT = 8001
CACHE_SECONDS = 30
_STARTED = time.time()
_cache = {"key": None, "at": 0.0, "data": None}
_state = {"proxy_warned": False}

status_bp = Blueprint("status", __name__)


def server_port():
    """TCP port on which gunicorn received the request (None outside gunicorn, for example in tests)."""
    sock = request.environ.get("gunicorn.socket")
    try:
        return sock.getsockname()[1] if sock is not None else None
    except (AttributeError, OSError, IndexError, TypeError):
        return None


def _not_found():
    return Response("Not found.", status=404, mimetype="text/plain")


def early_checks():
    """Before anything else: separate the two ports and warn about an ignored proxy header."""
    on_status_port = server_port() == STATUS_PORT
    if on_status_port != (request.endpoint == "status.status"):
        return _not_found()
    cfg = current_app.config
    if (not on_status_port and not _state["proxy_warned"] and cfg.get("PRODUCTION") and cfg.get("TRUSTED_PROXIES") == 0
            and request.headers.get("X-Forwarded-For")):
        _state["proxy_warned"] = True
        current_app.logger.warning("X-Forwarded-For received while TRUSTED_PROXIES=0: every request appears to come from the proxy IP, "
                                   "so the per-IP login limits are shared by all clients. See .env.example.")
    return None


def _readonly(path):
    """Read-only SQLite connection, or None if the file does not exist (no file is ever created here)."""
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _collect(now):
    conn = accounts_connect()
    try:
        accounts = conn.execute("SELECT role, active FROM accounts").fetchall()
        since = utc_iso(now - 86400)
        failed = conn.execute("SELECT COUNT(*) FROM security_events WHERE event='login_failure' AND ts>?", (since,)).fetchone()[0]
        alerts = conn.execute("SELECT COUNT(*) FROM security_events WHERE outcome='alert' AND ts>?", (since,)).fetchone()[0]
        last_login = conn.execute("SELECT MAX(ts) FROM security_events WHERE event='login_success'").fetchone()[0]
    finally:
        conn.close()

    last_upload = None
    bid = _readonly(bid_db_path())
    if bid is not None:
        try:
            last_upload = bid.execute(f"SELECT MAX({_UP.n('uploaded_at')}) FROM {_UP.name}").fetchone()[0]
        except sqlite3.Error:
            pass
        finally:
            bid.close()

    return {
        "app": "bidder",
        "version": current_app.config["APP_VERSION"],
        "status": "ok",
        "generated_at": utc_iso(now),
        "uptime_seconds": int(now - _STARTED),
        "accounts": {"total": len(accounts), "active": sum(1 for a in accounts if a["active"]),
                     "admins": sum(1 for a in accounts if a["role"] == "admin" and a["active"])},
        "bid": {"last_upload_at": last_upload},
        "security": {"last_login_at": last_login, "failed_logins_24h": failed, "alerts_24h": alerts},
    }


def snapshot():
    cfg, now = current_app.config, time.time()
    key = cfg["APPDATA_DIR"]
    if _cache["data"] is None or _cache["key"] != key or now - _cache["at"] >= CACHE_SECONDS:
        _cache.update(key=key, at=now, data=_collect(now))
    return _cache["data"]


@status_bp.route("/api/status")
def status():
    if not current_app.config.get("STATUS_API"):
        return _not_found()
    return jsonify(snapshot())
