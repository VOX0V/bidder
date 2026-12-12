"""Storage helpers: paths and SQLite connections.

Layout on disk:
    appdata/db/users.db                    accounts, security log, login failures
    appdata/db/bid.db                      shared bid data imported from bid package PDFs
    appdata/fields.yml                     shared field configuration (admins)
    users/<username>/<username>_bid.db     one account's own data (trip selection)
"""
import contextlib
import re
import shutil
import sqlite3
import time
from pathlib import Path

from flask import current_app, g

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows development machines
    fcntl = None


def appdata_root():
    return Path(current_app.config["APPDATA_DIR"])


@contextlib.contextmanager
def startup_lock():
    """Serialise first-run initialisation across gunicorn workers, which boot at the same time."""
    appdata_root().mkdir(parents=True, exist_ok=True)
    with open(appdata_root() / ".startup.lock", "w") as handle:
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(handle, fcntl.LOCK_UN)


def db_dir():
    path = appdata_root() / "db"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _open(path):
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def accounts_db_path():
    return db_dir() / "users.db"


def bid_db_path():
    return db_dir() / "bid.db"


def accounts_connect():
    return _open(accounts_db_path())


def bid_connect():
    return _open(bid_db_path())


# --- per-user data (users/<username>/) ---

def users_root():
    return Path(current_app.config["USERS_DIR"])


def current_username():
    return getattr(g, "username", None)


def valid_username(username):
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{3,32}", str(username or "")))


def user_root(username=None):
    username = username or current_username()
    if not username:
        raise RuntimeError("No current user.")
    if not valid_username(username):
        raise ValueError(f"Invalid username: {username}")
    return users_root() / username


def user_db_path(username=None):
    username = username or current_username()
    root = user_root(username)
    root.mkdir(parents=True, exist_ok=True)
    return root / f"{username}_bid.db"


def user_connect(username=None):
    return _open(user_db_path(username))


def archive_user_dir(username):
    """Set aside (never erase) the data folder of a deleted or orphaned account.

    A new account with the same name must never inherit old data. The folder is moved to
    users/.deleted/<name>_<timestamp>/ (the leading dot cannot be confused with a valid username).
    """
    if not valid_username(username):
        return None
    source = users_root() / username
    if not source.exists():
        return None
    target_root = users_root() / ".deleted"
    target_root.mkdir(parents=True, exist_ok=True)
    target = target_root / f"{username}_{int(time.time())}"
    shutil.move(str(source), str(target))
    return target


def purge_deleted(days, *, dry_run=False):
    """PERMANENTLY delete the folders of users/.deleted/ archived more than `days` days ago.

    Returns the folder names concerned; with dry_run nothing is deleted.
    """
    root = users_root() / ".deleted"
    if not root.is_dir():
        return []
    limit, removed = time.time() - days * 86400, []
    for entry in sorted(root.iterdir()):
        if entry.is_symlink() or not entry.is_dir():
            continue
        try:
            stamp = int(entry.name.rsplit("_", 1)[1])
        except (IndexError, ValueError):
            stamp = int(entry.stat().st_mtime)
        if stamp < limit:
            if not dry_run:
                shutil.rmtree(entry)
            removed.append(entry.name)
    return removed
