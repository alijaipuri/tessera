"""Tessera's application database (SQLite, stdlib only).

Holds what must survive restarts and be queryable: users, sessions, invite codes, the audit log of every
state-changing request, and durable copies of alerts and trades. Market data and model state stay in
their own files (they are large arrays, not rows). The schema is versioned with PRAGMA user_version so
it can be migrated forward, and the SQL is kept portable so a Postgres backend can replace it later.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time

PATH = os.environ.get("TESSERA_DB", "data/tessera.db")

MIGRATIONS = [
    # v1
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        pw_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
        created INTEGER NOT NULL,
        last_login INTEGER,
        disabled INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created INTEGER NOT NULL,
        expires INTEGER NOT NULL,
        ip TEXT, ua TEXT
    );
    CREATE INDEX sessions_user ON sessions(user_id);
    CREATE TABLE invites (
        code_hash TEXT PRIMARY KEY,
        hint TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
        created_by INTEGER REFERENCES users(id),
        created INTEGER NOT NULL,
        expires INTEGER NOT NULL,
        used_by INTEGER REFERENCES users(id),
        used_at INTEGER
    );
    CREATE TABLE audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        t INTEGER NOT NULL,
        user TEXT, ip TEXT,
        method TEXT, path TEXT, status INTEGER,
        detail TEXT
    );
    CREATE INDEX audit_t ON audit(t);
    CREATE TABLE alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        t INTEGER NOT NULL, level TEXT NOT NULL, text TEXT NOT NULL, source TEXT
    );
    CREATE INDEX alerts_t ON alerts(t);
    CREATE TABLE trades (
        key TEXT PRIMARY KEY,
        run INTEGER, symbol TEXT, side INTEGER, mode TEXT,
        t_entry INTEGER, t_exit INTEGER, entry REAL, exit REAL,
        qty REAL, pnl REAL, r REAL, fees REAL, funding REAL, reason TEXT, model TEXT,
        data TEXT
    );
    CREATE INDEX trades_t ON trades(t_exit);
    CREATE INDEX trades_sym ON trades(symbol);
    """,
]

_local = threading.local()
_init_lock = threading.Lock()
_ready: set = set()


def connect(path: str | None = None) -> sqlite3.Connection:
    """One connection per thread per path; migrated on first use."""
    path = path or PATH
    cache = getattr(_local, "conns", None)
    if cache is None:
        cache = _local.conns = {}
    con = cache.get(path)
    if con is None:
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
        con = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=5000")
        with _init_lock:
            if path not in _ready:
                migrate(con)
                _ready.add(path)
                try:
                    os.chmod(path, 0o600)            # password hashes and sessions: owner-only
                except OSError:
                    pass
        cache[path] = con
    return con


def migrate(con: sqlite3.Connection) -> int:
    v = con.execute("PRAGMA user_version").fetchone()[0]
    for i, sql in enumerate(MIGRATIONS[v:], start=v + 1):
        con.executescript("BEGIN;" + sql + f"PRAGMA user_version={i};COMMIT;")
    return len(MIGRATIONS)


def now() -> int:
    return int(time.time() * 1000)


# ------------------------------------------------------------------ audit
def audit(user: str | None, ip: str | None, method: str, path: str, status: int, detail: dict | None = None,
          db: str | None = None) -> None:
    connect(db).execute("INSERT INTO audit (t, user, ip, method, path, status, detail) VALUES (?,?,?,?,?,?,?)",
                        (now(), user, ip, method, path, status, json.dumps(detail or {}, separators=(",", ":"))))


def audit_rows(limit: int = 200, db: str | None = None) -> list[dict]:
    rows = connect(db).execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(r), "detail": json.loads(r["detail"] or "{}")} for r in rows]


# ------------------------------------------------------------------ alerts
def save_alert(a: dict, db: str | None = None) -> None:
    connect(db).execute("INSERT INTO alerts (t, level, text, source) VALUES (?,?,?,?)",
                        (a["t"], a["level"], a["text"], a.get("source")))


def recent_alerts(limit: int = 200, db: str | None = None) -> list[dict]:
    rows = connect(db).execute("SELECT t, level, text, source FROM alerts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ trades
TRADE_COLS = ("run", "symbol", "side", "mode", "t_entry", "t_exit", "entry", "exit", "qty", "pnl", "r", "fees",
              "funding", "reason", "model")


def sync_trades(trades: list, db: str | None = None) -> int:
    """Upsert harness trades (objects or dicts). Key = symbol + entry time + run, stable across restarts."""
    con = connect(db)
    n = 0
    con.execute("BEGIN")
    try:
        for tr in trades:
            d = tr if isinstance(tr, dict) else dict(tr.__dict__)
            key = f"{d.get('run', 1)}:{d['symbol']}:{d['t_entry']}"
            vals = [d.get(c) for c in TRADE_COLS]
            extra = {k: v for k, v in d.items() if k not in TRADE_COLS and isinstance(v, (int, float, str, bool, type(None)))}
            cur = con.execute(
                f"INSERT OR IGNORE INTO trades (key, {', '.join(TRADE_COLS)}, data) VALUES (?{', ?' * len(TRADE_COLS)}, ?)",
                [key, *vals, json.dumps(extra, separators=(",", ":"))])
            n += cur.rowcount
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return n


def query_trades(symbol: str | None = None, t0: int | None = None, t1: int | None = None, limit: int = 5000,
                 db: str | None = None) -> list[dict]:
    q, a = "SELECT * FROM trades WHERE 1=1", []
    if symbol:
        q += " AND symbol = ?"; a.append(symbol)
    if t0:
        q += " AND t_exit >= ?"; a.append(t0)
    if t1:
        q += " AND t_exit < ?"; a.append(t1)
    q += " ORDER BY t_exit DESC LIMIT ?"; a.append(limit)
    return [{k: r[k] for k in r.keys() if k != "data"} for r in connect(db).execute(q, a).fetchall()]
