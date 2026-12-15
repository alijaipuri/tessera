"""
Latency lab: tick-to-book latency of the feed handler and per-operation
latency of the matching engine, reported as percentile distributions
(p50 / p90 / p99 / p99.9 / max) the way trading firms report them.
"""
from __future__ import annotations

import json
import os
import platform
import random
import time

import numpy as np

from .book import BUY, SELL, OrderBook
from .itch import ItchReplayer

PCTS = (50, 90, 99, 99.9)


def _summ(a) -> dict:
    a = np.asarray(a, dtype=np.int64)
    if not len(a):
        return {}
    out = {f"p{p:g}": float(np.percentile(a, p)) for p in PCTS}
    out.update(mean=float(a.mean()), max=float(a.max()), n=int(len(a)))
    return out


def _hist(a, bins=None) -> dict:
    a = np.asarray(a, dtype=np.int64)
    bins = bins if bins is not None else np.logspace(1.5, 5.5, 48)
    h, e = np.histogram(np.clip(a, bins[0], bins[-1]), bins=bins)
    return {"edges": [float(x) for x in e], "counts": [int(x) for x in h]}


def bench_feed(itch_path: str) -> dict:
    # pass 1: raw throughput (no per-message timing overhead)
    r = ItchReplayer().run(itch_path)
    thr = {"messages": r.total_messages, "seconds": r.elapsed_s,
           "msgs_per_sec": r.total_messages / r.elapsed_s if r.elapsed_s else 0}
    # pass 2: per-message decode + book update latency
    r2 = ItchReplayer(measure_latency=True).run(itch_path)
    allv = np.concatenate([np.frombuffer(a, dtype=np.int64) for a in r2.latency.values()])
    per_type = {k: _summ(np.frombuffer(v, dtype=np.int64)) for k, v in r2.latency.items()}
    return {"throughput": thr, "all": _summ(allv), "per_type": per_type, "hist": _hist(allv)}


def bench_matching(n_ops: int = 300_000, seed: int = 1) -> dict:
    rng = random.Random(seed)
    book = OrderBook("BENCH")
    live: list[int] = []
    oid = 0
    mid = 5000
    for _ in range(2000):  # warm book
        oid += 1
        side = BUY if rng.random() < 0.5 else SELL
        px = (mid - 1 - int(rng.expovariate(0.3))) if side == BUY else (mid + 1 + int(rng.expovariate(0.3)))
        book.submit_limit(oid, side, px * 100, 100 * rng.randint(1, 5))
        live.append(oid)
    lat = {"limit": [], "cancel": [], "market": []}
    clock = time.perf_counter_ns
    for _ in range(n_ops):
        u = rng.random()
        if u < 0.6:
            oid += 1
            side = BUY if rng.random() < 0.5 else SELL
            px = (mid - int(rng.expovariate(0.3))) if side == BUY else (mid + 1 + int(rng.expovariate(0.3)))
            q = 100 * rng.randint(1, 5)
            t0 = clock()
            book.submit_limit(oid, side, px * 100, q)
            lat["limit"].append(clock() - t0)
            live.append(oid)
        elif u < 0.9 and live:
            i = int(rng.random() * len(live))
            o = live[i]
            live[i] = live[-1]
            live.pop()
            t0 = clock()
            book.delete(o)
            lat["cancel"].append(clock() - t0)
        else:
            t0 = clock()
            book.submit_market(BUY if rng.random() < 0.5 else SELL, 100 * rng.randint(1, 4))
            lat["market"].append(clock() - t0)
        if rng.random() < 0.001:
            m = book.mid()
            if m:
                mid = int(m / 100)
    allv = np.concatenate([np.array(v) for v in lat.values()])
    return {"ops": n_ops, "all": _summ(allv), "per_op": {k: _summ(v) for k, v in lat.items()},
            "hist": _hist(allv), "resting_orders": len(book)}


def run_bench(itch_path: str, out_dir: str = "reports") -> dict:
    rep = {
        "machine": {"python": platform.python_version(), "platform": platform.platform(),
                    "processor": platform.processor() or platform.machine()},
        "feed": bench_feed(itch_path),
        "matching": bench_matching(),
        "source": os.path.basename(itch_path),
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "latency.json"), "w") as f:
        json.dump(rep, f, indent=2)
    _plot(rep, out_dir)
    return rep


def _plot(rep: dict, out_dir: str) -> None:
    from .viz import COLORS, MUTED, style
    plt = style()
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.4))
    for ax, key, title, c in ((axes[0], "feed", "ITCH decode + book update", COLORS[0]),
                              (axes[1], "matching", "Matching engine op", COLORS[1])):
        h = rep[key]["hist"]
        e = np.array(h["edges"])
        ax.bar(e[:-1], h["counts"], width=np.diff(e) * 0.92, align="edge", color=c)
        ax.set_xscale("log")
        s = rep[key]["all"]
        for p, ls in (("p50", "-"), ("p99", "--"), ("p99.9", ":")):
            ax.axvline(s[p], color=MUTED, ls=ls, lw=1)
            ax.text(s[p], ax.get_ylim()[1] * 0.92, f" {p} {s[p]/1000:.2f}µs", color=MUTED, fontsize=8)
        ax.set_title(title)
        ax.set_xlabel("nanoseconds (log)")
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "latency.png"), dpi=130)
    plt.close(fig)
