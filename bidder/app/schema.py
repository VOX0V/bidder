"""Database schema, read from schema.yml (single definition of every table and column of the bid database).

The code refers to a column by its key; the real column name comes from the file. Renaming a name in schema.yml does
not touch the code, the API or fields.yml, which all use keys.
"""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

SQL_TYPES = {"text": "TEXT", "integer": "INTEGER", "real": "REAL"}
KINDS = {"text", "longtext", "int", "duration", "bool", "decimal"}
NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")


@dataclass(frozen=True)
class Column:
    position: int
    key: str
    name: str
    type: str
    primary_key: bool = False
    always: bool = False
    label: str = None
    kind: str = None
    note: str = ""


class Table:
    def __init__(self, key, name, columns, indexes, database):
        self.key, self.name, self.indexes, self.database = key, name, indexes, database
        self.columns = sorted(columns, key=lambda c: c.position)
        self._by_key = {c.key: c for c in self.columns}

    def column(self, key):
        return self._by_key[key]

    def n(self, key):
        """Real column name of a key."""
        return self._by_key[key].name

    def names(self, keys):
        return ", ".join(self.n(k) for k in keys)

    def select(self, keys):
        """Select list returning each column under its key."""
        return ", ".join(self.n(k) if self.n(k) == k else f"{self.n(k)} AS {k}" for k in keys)

    def create_sql(self):
        parts = []
        for c in self.columns:
            sql = f"{c.name} {SQL_TYPES[c.type]}"
            if c.primary_key:
                sql += " PRIMARY KEY AUTOINCREMENT" if c.type == "integer" else " PRIMARY KEY"
            parts.append(sql)
        return f"CREATE TABLE IF NOT EXISTS {self.name} ({', '.join(parts)})"

    def index_sql(self):
        return [f"CREATE INDEX IF NOT EXISTS idx_{self.name}_{self.n(k)} ON {self.name} ({self.n(k)})" for k in self.indexes]


def _fail(message):
    raise ValueError("schema.yml: " + message)


@lru_cache(maxsize=1)
def _load():
    data = yaml.safe_load(Path(__file__).with_name("schema.yml").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tables"), dict):
        _fail("a 'tables' mapping is expected.")
    tables = {}
    for tkey, raw in data["tables"].items():
        name = raw.get("name")
        if not isinstance(name, str) or not NAME_RE.fullmatch(name):
            _fail(f"{tkey}: invalid table name.")
        columns = []
        for c in raw.get("columns") or []:
            col = Column(position=c["position"], key=c["key"], name=c["name"], type=c["type"],
                         primary_key=bool(c.get("primary_key")), always=bool(c.get("always")), label=c.get("label"),
                         kind=c.get("kind"), note=c.get("note") or "")
            if not isinstance(col.position, int) or not NAME_RE.fullmatch(col.key) or not NAME_RE.fullmatch(col.name):
                _fail(f"{tkey}.{col.key}: invalid position, key or name.")
            if col.type not in SQL_TYPES:
                _fail(f"{tkey}.{col.key}: type must be one of {', '.join(SQL_TYPES)}.")
            if col.label is not None and col.kind not in KINDS:
                _fail(f"{tkey}.{col.key}: kind must be one of {', '.join(sorted(KINDS))}.")
            columns.append(col)
        for attr in ("position", "key", "name"):
            values = [getattr(c, attr) for c in columns]
            if len(values) != len(set(values)):
                _fail(f"{tkey}: duplicate {attr}.")
        indexes = raw.get("indexes") or []
        if any(k not in {c.key for c in columns} for k in indexes):
            _fail(f"{tkey}: unknown key in indexes.")
        if raw.get("database") not in ("bid", "user"):
            _fail(f"{tkey}: database must be bid or user.")
        tables[tkey] = Table(tkey, name, columns, indexes, raw["database"])
    return tables


def table(key):
    return _load()[key]
