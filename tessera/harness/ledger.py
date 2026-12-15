"""Verifiable forecast ledger.

Every live bar, the calibrated forecasts of every model for every symbol are written to an append-only
file as one block, chained by SHA-256: each block's hash covers its content *and* the previous block's hash.
Changing any past forecast (or deleting, inserting or reordering a block) breaks every hash after it.

This proves the record was not edited **after the head hash was published somewhere you don't control**
(a git commit, a post, an e-mail). On its own machine a chain can be rewritten end to end, which is why
the terminal shows the head hash for you to publish. Backfill forecasts are not in the ledger: only
forecasts issued live, before their outcome was known (the outcome arrives H bars = 1 hour later).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time

import numpy as np

from .quant import QUESTIONS

PATH = "data/ledger.jsonl"
GENESIS = "0" * 64
BAR_MS = 300_000


def _canon(block: dict) -> bytes:
    return json.dumps(block, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def block_hash(block: dict) -> str:
    """Hash of a block without its own 'h' field."""
    return hashlib.sha256(_canon({k: v for k, v in block.items() if k != "h"})).hexdigest()


class Ledger:
    def __init__(self, path: str = PATH):
        self.path = path
        self.lock = threading.Lock()
        self.n, self.head, self.last_t, self.first_t = 0, GENESIS, None, None
        if os.path.exists(path):
            with open(path) as f:
                for line in f:
                    if line.strip():
                        b = json.loads(line)
                        self.n, self.head, self.last_t = b["i"] + 1, b["h"], b["t"]
                        self.first_t = self.first_t or b["t"]

    def append_bars(self, h, t0: int, t1: int) -> int:
        """Write one block per bar t in [t0, t1) that has forecasts and is newer than the ledger."""
        added = 0
        with self.lock, open(self.path, "a") as f:
            for t in range(t0, t1):
                ts = int(h.ts[t])
                if self.last_t is not None and ts <= self.last_t:
                    continue
                fc = {}
                for i, s in enumerate(h.syms):
                    row = {}
                    for m in h.cfg.models:
                        v = {}
                        for q in QUESTIONS:
                            p = h.C[m][q][i, t]
                            if np.all(np.isfinite(p)):
                                v[q] = [round(float(x), 4) for x in p]
                        if v:
                            row[m] = v
                    if row:
                        fc[s] = row
                if not fc:
                    continue
                block = {"i": self.n, "t": ts, "issued": int(time.time() * 1000), "prev": self.head,
                         "primary": h.cfg.primary, "evo": h.evo.champion["id"] if h.evo else None, "f": fc}
                block["h"] = block_hash(block)
                f.write(json.dumps(block, separators=(",", ":")) + "\n")
                self.n, self.head, self.last_t = self.n + 1, block["h"], ts
                self.first_t = self.first_t or ts
                added += 1
        return added

    def status(self) -> dict:
        return {"blocks": self.n, "head": self.head, "first_t": self.first_t, "last_t": self.last_t,
                "path": self.path, "bytes": os.path.getsize(self.path) if os.path.exists(self.path) else 0}

    def recent(self, k: int = 12) -> list[dict]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, "rb") as f:
            f.seek(0, 2)
            size, buf = f.tell(), b""
            pos = size
            while pos > 0 and buf.count(b"\n") <= k:
                step = min(65536, pos)
                pos -= step
                f.seek(pos)
                buf = f.read(step) + buf
        out = []
        for line in buf.decode().strip().splitlines()[-k:]:
            try:
                b = json.loads(line)
            except ValueError:
                continue
            out.append({"i": b["i"], "t": b["t"], "issued": b["issued"], "prev": b["prev"], "h": b["h"],
                        "symbols": len(b["f"]), "evo": b.get("evo"),
                        "lead_s": round((b["issued"] - b["t"] - BAR_MS) / 1000, 1)})   # t is the bar's open time
        return out[::-1]


def verify(path: str = PATH) -> dict:
    """Recompute the whole chain. Returns the first broken block, if any."""
    if not os.path.exists(path):
        return {"ok": True, "blocks": 0, "head": GENESIS}
    prev, n, t_last = GENESIS, 0, None
    with open(path) as f:
        for line in f:
            if not line.strip():
                continue
            b = json.loads(line)
            if b.get("i") != n:
                return {"ok": False, "blocks": n, "bad_block": n, "why": "index out of sequence (block missing or inserted)"}
            if b.get("prev") != prev:
                return {"ok": False, "blocks": n, "bad_block": n, "why": "previous-hash link broken"}
            if block_hash(b) != b.get("h"):
                return {"ok": False, "blocks": n, "bad_block": n, "why": "content does not match its hash (edited)"}
            if t_last is not None and b["t"] <= t_last:
                return {"ok": False, "blocks": n, "bad_block": n, "why": "bar times not increasing"}
            prev, n, t_last = b["h"], n + 1, b["t"]
    return {"ok": True, "blocks": n, "head": prev}
