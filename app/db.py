import os
import sqlite3
from contextlib import contextmanager

from catalog import CATALOG

DB_PATH = os.environ.get("BIDDER_DB", "/data/bidder.db")
SQLTYPE = {"text": "TEXT", "int": "INTEGER", "duration": "INTEGER", "bool": "INTEGER"}


def schema():
    parts = ["CREATE TABLE IF NOT EXISTS imports(id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT, "
             "imported_at TEXT DEFAULT CURRENT_TIMESTAMP, signature TEXT, base_fleet TEXT);"]
    for table, fields in CATALOG.items():
        cols = ["id INTEGER PRIMARY KEY AUTOINCREMENT"]
        if table != "pairings":
            cols.append("pairing_pk INTEGER")
        cols += [f"{k} {SQLTYPE[kind]}" for k, _, kind in fields]
        parts.append(f"CREATE TABLE IF NOT EXISTS {table}({', '.join(cols)});")
    return "\n".join(parts)


@contextmanager
def conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(schema())


def insert(c, table, row):
    cols = list(row)
    cur = c.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                    [row[k] for k in cols])
    return cur.lastrowid


def purge(c):
    for t in ("legs", "duties", "pairings", "imports"):
        c.execute(f"DELETE FROM {t}")
