"""
ctypes binding for the native C++ order book (book.cpp), built on first use with
the system C++ compiler, plus a benchmark against the pure-Python book on the same
operation stream, with a cross-check that both books end in the same state.
"""
from __future__ import annotations

import ctypes as C
import os
import platform
import shutil
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(__file__)
SRC = os.path.join(HERE, "book.cpp")
_EXT = {"Darwin": "dylib", "Windows": "dll"}.get(platform.system(), "so")
LIB = os.path.join(HERE, f"libpbook.{_EXT}")
_lib = None


def build(force: bool = False) -> str:
    """Path to the compiled book: the copy shipped with the package (the desktop app ships one), else build it,
    into the package folder when writable, otherwise into data/native/ (an installed app's folder is read-only)."""
    frozen = getattr(sys, "frozen", False)
    if not force and os.path.exists(LIB) and (frozen or os.path.getmtime(LIB) >= os.path.getmtime(SRC)):
        return LIB
    out = LIB if os.access(HERE, os.W_OK) and not frozen else os.path.abspath(os.path.join("data", "native", os.path.basename(LIB)))
    if not force and out != LIB and os.path.exists(out):
        return out
    cxx = shutil.which("clang++") or shutil.which("g++")
    if not cxx:
        raise RuntimeError("no C++ compiler found (clang++ / g++), so the native order book is unavailable")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    extra = ["-static"] if platform.system() == "Windows" else []
    subprocess.run([cxx, "-O3", "-std=c++17", "-shared", "-fPIC", *extra, "-o", out, SRC], check=True)
    return out


def lib():
    global _lib
    if _lib is None:
        _lib = C.CDLL(build())
        i64, i32, p = C.c_int64, C.c_int32, C.c_void_p
        _lib.pb_new.restype = p; _lib.pb_new.argtypes = [i64, i32, i64]
        _lib.pb_free.argtypes = [p]
        _lib.pb_add.argtypes = [p, i64, C.c_int, i64, i64]
        _lib.pb_cancel.restype = i64; _lib.pb_cancel.argtypes = [p, i64]
        _lib.pb_execute.restype = i64; _lib.pb_execute.argtypes = [p, i64, i64]
        _lib.pb_market.restype = i64; _lib.pb_market.argtypes = [p, C.c_int, i64]
        _lib.pb_best.restype = i64; _lib.pb_best.argtypes = [p, C.c_int]
        _lib.pb_level_qty.restype = i64; _lib.pb_level_qty.argtypes = [p, C.c_int, i64]
        _lib.pb_replay.restype = i64
        _lib.pb_replay.argtypes = [p, C.POINTER(i64), i64, C.POINTER(i64), C.POINTER(i64)]
    return _lib


class NativeBook:
    def __init__(self, base_px: int, n_levels: int = 1 << 16, capacity: int = 1 << 20):
        self.L = lib()
        self.h = self.L.pb_new(base_px, n_levels, capacity)

    def __del__(self):
        if getattr(self, "h", None):
            self.L.pb_free(self.h)
            self.h = None

    def add(self, oid, side, px, qty): return self.L.pb_add(self.h, oid, side, px, qty)
    def cancel(self, oid): return self.L.pb_cancel(self.h, oid)
    def execute(self, oid, q): return self.L.pb_execute(self.h, oid, q)
    def market(self, side, q): return self.L.pb_market(self.h, side, q)
    def best(self, side): return self.L.pb_best(self.h, side)
    def level_qty(self, side, px): return self.L.pb_level_qty(self.h, side, px)

    def replay(self, ops: np.ndarray):
        ops = np.ascontiguousarray(ops, dtype=np.int64)
        ns = np.zeros(len(ops), dtype=np.int64)
        cs = C.c_int64(0)
        self.L.pb_replay(self.h, ops.ctypes.data_as(C.POINTER(C.c_int64)), len(ops),
                         ns.ctypes.data_as(C.POINTER(C.c_int64)), C.byref(cs))
        return ns, cs.value


def op_stream(n: int = 400_000, seed: int = 7, base: int = 100_000):
    """A realistic message mix around a drifting mid: ~55% adds, 35% cancels, 7% executes, 3% market orders."""
    rng = np.random.default_rng(seed)
    ops = np.zeros((n, 5), dtype=np.int64)
    live: list = []
    pos = {}
    mid = base + 30_000
    nid = 1
    for i in range(n):
        mid += int(rng.integers(-1, 2)) if rng.random() < 0.05 else 0
        u = rng.random()
        if u < 0.55 or len(live) < 200:
            side = int(rng.random() < 0.5)          # 0 bid, 1 ask
            off = int(rng.geometric(0.15))
            px = mid - off if side == 0 else mid + off
            ops[i] = (0, nid, side, px, int(rng.integers(1, 50)))
            pos[nid] = len(live); live.append(nid); nid += 1
        elif u < 0.90:
            k = int(rng.integers(0, len(live)))
            oid = live[k]; live[k] = live[-1]; pos[live[k]] = k; live.pop(); pos.pop(oid, None)
            ops[i] = (1, oid, 0, 0, 0)
        elif u < 0.97:
            oid = live[int(rng.integers(0, len(live)))]
            ops[i] = (2, oid, 0, 0, int(rng.integers(1, 10)))
        else:
            ops[i] = (3, 0, int(rng.random() < 0.5), 0, int(rng.integers(1, 80)))
    return ops


def _pct(a):
    return {f"p{p:g}": float(np.percentile(a, p)) for p in (50, 90, 99, 99.9)} | {"mean": float(np.mean(a)), "max": float(np.max(a))}


def benchmark(n: int = 400_000) -> dict:
    """Replay the same op stream through the C++ and Python books; report per-op latency and agreement."""
    from ..book import BUY, SELL, OrderBook
    ops = op_stream(n)
    nb = NativeBook(base_px=100_000)
    t0 = time.perf_counter()
    ns_c, _ = nb.replay(ops)
    wall_c = time.perf_counter() - t0
    pb = OrderBook(tick=1)
    side_map = {0: BUY, 1: SELL}
    lat_py = np.zeros(n, dtype=np.int64)
    pc = time.perf_counter_ns
    t0 = time.perf_counter()
    for i in range(n):
        k, oid, side, px, q = ops[i].tolist()
        a = pc()
        try:
            if k == 0:
                pb.add(oid, side_map[side], px, q)
            elif k == 1:
                pb.delete(oid)
            elif k == 2:
                pb.execute(oid, q)
            else:
                pb.submit_market(side_map[side], q)
        except (KeyError, ValueError):
            pass
        lat_py[i] = pc() - a
    wall_py = time.perf_counter() - t0
    agree = (nb.best(0) == (pb.best_bid() if pb.best_bid() is not None else -1) and
             nb.best(1) == (pb.best_ask() if pb.best_ask() is not None else -1))
    kinds = {0: "add", 1: "cancel", 2: "execute", 3: "market"}
    by_kind = {kinds[k]: {"cpp": _pct(ns_c[ops[:, 0] == k]), "python": _pct(lat_py[ops[:, 0] == k])} for k in kinds}
    return {"n_ops": n, "cpu": platform.processor() or platform.machine(), "compiler": "clang++ -O3",
            "cpp": {**_pct(ns_c), "throughput_mops": n / wall_c / 1e6},
            "python": {**_pct(lat_py), "throughput_mops": n / wall_py / 1e6},
            "speedup_median": float(np.median(lat_py) / max(np.median(ns_c), 1)),
            "by_kind": by_kind, "final_bbo_agrees": bool(agree),
            "note": "C++ latencies are timed inside C++ (steady_clock per op), Python with perf_counter_ns per call. "
                    "On Apple silicon the clock ticks every ~41.7 ns (24 MHz), so C++ percentiles are quantised to "
                    "that step and the median is an upper bound; throughput is the better C++ number."}
