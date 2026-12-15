"""Persistence: the full harness state (pickle) and an append-only SQLite audit log
of every forecast, label, trade and event."""
from __future__ import annotations

import os
import pickle
import sqlite3
from dataclasses import asdict

import numpy as np

from .quant import K, QUESTIONS

STATE = "data/harness/state.pkl"
DB = "data/harness/harness.db"


def save_state(h, path: str = STATE) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        pickle.dump(h, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, path)


class _Unpickler(pickle.Unpickler):
    """Loads state saved under the project's former package names."""
    def find_class(self, module, name):
        for old in ("parallax.", "tickforge."):
            if module.startswith(old):
                module = "tessera." + module[len(old):]
        return super().find_class(module, name)


def load_state(path: str = STATE):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return _Unpickler(f).load()


def write_db(h, path: str = DB) -> int:
    """Rewrite the audit database from the in-memory state. Returns forecast rows."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    cur = con.cursor()
    cols = ["ts INTEGER", "symbol TEXT", "model TEXT", "close REAL", "sigma REAL", "weight_json TEXT"]
    for q in QUESTIONS:
        for kind in ("raw", "cal", "base"):
            cols += [f"{kind}_{q}_{c} REAL" for c in range(K[q])]
        cols.append(f"y_{q} INTEGER")
    cols += ["ev_long REAL", "ev_short REAL", "decision INTEGER", "reason TEXT"]
    cur.execute("DROP TABLE IF EXISTS forecasts")
    cur.execute(f"CREATE TABLE forecasts ({', '.join(cols)})")
    n_rows = 0
    import json
    for m in h.cfg.models:
        wj = json.dumps(h.weights[m])
        for i, s in enumerate(h.syms):
            have = np.isfinite(h.P[m]["dir"][i, :, 0])
            idx = np.nonzero(have)[0]
            if not len(idx):
                continue
            parts = [h.ts[idx][:, None], h.bars[s][idx, 4][:, None], h.sigma[s][idx][:, None]]
            for q in QUESTIONS:
                parts += [h.P[m][q][i, idx], h.C[m][q][i, idx], h.B[q][i, idx], h.Y[s][q][idx][:, None]]
            parts += [h.ev[i, idx], h.decision[i, idx][:, None]]
            A = np.hstack([p.astype(float) for p in parts])
            rows = []
            for r, t in zip(A, idx):
                vals = [None if not np.isfinite(v) else float(v) for v in r]
                rec = [int(vals[0]), s, m, vals[1], vals[2], wj] + vals[3:]
                rec.append(h.reason.get((i, int(t))) if m == h.cfg.primary else None)
                rows.append(rec)
            cur.executemany(f"INSERT INTO forecasts VALUES ({','.join('?' * len(rows[0]))})", rows)
            n_rows += len(rows)
    cur.execute("DROP TABLE IF EXISTS trades")
    tcols = list(asdict(h.trades[0]).keys()) if h.trades else ["symbol"]
    cur.execute(f"CREATE TABLE trades ({', '.join(tcols)})")
    if h.trades:
        cur.executemany(f"INSERT INTO trades VALUES ({','.join('?' * len(tcols))})",
                        [tuple(asdict(t).values()) for t in h.trades])
    cur.execute("DROP TABLE IF EXISTS events")
    cur.execute("CREATE TABLE events (t INTEGER, level TEXT, text TEXT)")
    cur.executemany("INSERT INTO events VALUES (?,?,?)", [(e["t"], e["level"], e["text"]) for e in h.events])
    cur.execute("CREATE INDEX IF NOT EXISTS ix_f ON forecasts(symbol, model, ts)")
    con.commit()
    con.close()
    return n_rows
