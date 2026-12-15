"""Backtests: single run, alpha-mode comparison, latency sweep, toxicity sweep."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict

from .sim import LatencyConfig, MarketConfig, MarketSimulator
from .strategy import GLFTMarketMaker, MMParams


def run_one(duration_s: float = 1800, market: MarketConfig | None = None,
            params: MMParams | None = None, latency: LatencyConfig | None = None) -> dict:
    market = market or MarketConfig()
    params = params or MMParams()
    latency = latency or LatencyConfig()
    strat = GLFTMarketMaker(params)
    sim = MarketSimulator(market, strategy=strat, latency=latency)
    t0 = time.perf_counter()
    sim.run_for(duration_s)
    wall = time.perf_counter() - t0
    st = sim.account.stats(sim.mid())
    curve = sim.account.curve
    step = max(1, len(curve) // 600)
    return {
        "stats": st,
        "curve": [[(c[0] - curve[0][0]) / 1e9, c[1], c[2], c[3], c[4], c[5]] for c in curve[::step]],
        "events": sim.events, "wall_s": wall, "duration_s": duration_s,
        "market": asdict(market), "params": asdict(params), "latency": asdict(latency),
        "calibration": {k: strat.state.get(k) for k in ("sigma", "kappa", "A", "rls_r2", "rls_w")},
    }


SEEDS = (7, 11, 19, 23, 31)


def _job(args):
    duration_s, mkt, prm, lat = args
    r = run_one(duration_s, MarketConfig(**mkt), MMParams(**prm), LatencyConfig(**lat))
    return r


def _run_many(jobs, workers: int | None = None):
    """Fan independent simulations out over all CPU cores."""
    from concurrent.futures import ProcessPoolExecutor
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    if workers == 1:
        return [_job(j) for j in jobs]
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(_job, jobs))


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


def compare_alpha(duration_s: float = 1800, seeds=SEEDS, **mkt) -> dict:
    modes = ("none", "microprice", "online")
    jobs = [(duration_s, dict(seed=s, **mkt), dict(alpha_mode=m), {}) for m in modes for s in seeds]
    res = _run_many(jobs)
    out = {}
    for k, m in enumerate(modes):
        runs = res[k * len(seeds):(k + 1) * len(seeds)]
        out[m] = {"runs": [r["stats"] for r in runs], "curve": runs[0]["curve"],
                  "pnl_mean": _mean(r["stats"]["pnl_total"] for r in runs),
                  "sharpe_mean": _mean(r["stats"]["sharpe_annualised"] for r in runs),
                  "markouts_mean": {h: _mean(r["stats"]["markouts_ticks"][h] for r in runs)
                                    for h in runs[0]["stats"]["markouts_ticks"]}}
    return out


def latency_sweep(duration_s: float = 900, totals_us=(1, 30, 100, 300, 1_000, 3_000, 10_000),
                  seeds=SEEDS, alpha_mode: str = "online") -> list:
    jobs = [(duration_s, dict(seed=s), dict(alpha_mode=alpha_mode), dict(feed_us=t / 2, order_us=t / 2))
            for t in totals_us for s in seeds]
    res = _run_many(jobs)
    rows = []
    for k, t in enumerate(totals_us):
        runs = res[k * len(seeds):(k + 1) * len(seeds)]
        rows.append({"latency_us": t, "pnl_mean": _mean(r["stats"]["pnl_total"] for r in runs),
                     "pnl_runs": [r["stats"]["pnl_total"] for r in runs],
                     "markout_1s": _mean(r["stats"]["markouts_ticks"][1.0] for r in runs)})
    return rows


def toxicity_sweep(duration_s: float = 900, levels=(0.0, 0.5, 1.0, 2.0, 3.0), seeds=SEEDS) -> list:
    modes = ("none", "online")
    jobs = [(duration_s, dict(seed=s, toxicity=x), dict(alpha_mode=m), {})
            for x in levels for m in modes for s in seeds]
    res = _run_many(jobs)
    rows, n = [], len(seeds)
    for a, x in enumerate(levels):
        row = {"toxicity": x}
        for b, m in enumerate(modes):
            runs = res[(a * len(modes) + b) * n:(a * len(modes) + b + 1) * n]
            row[m] = _mean(r["stats"]["pnl_total"] for r in runs)
            row[f"{m}_markout_1s"] = _mean(r["stats"]["markouts_ticks"][1.0] for r in runs)
        rows.append(row)
    return rows


def run_suite(out_dir: str = "reports", duration_s: float = 1800, quick: bool = False) -> dict:
    d = duration_s if not quick else 300
    rep = {
        "headline": run_one(d),
        "alpha_compare": compare_alpha(d),
        "latency_sweep": latency_sweep(d / 2),
        "toxicity_sweep": toxicity_sweep(d / 2),
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "backtest.json"), "w") as f:
        json.dump(rep, f, indent=1, default=str)
    _plot(rep, out_dir)
    return rep


def _plot(rep: dict, out_dir: str) -> None:
    from .viz import COLORS, MUTED, style
    plt = style()
    fig, axes = plt.subplots(2, 2, figsize=(15, 8.5))

    ax = axes[0, 0]
    c = rep["headline"]["curve"]
    t = [r[0] / 60 for r in c]
    for idx, name, col in ((1, "total", COLORS[0]), (2, "spread capture", COLORS[1]),
                           (3, "rebates", COLORS[2]), (4, "inventory", COLORS[3])):
        ax.plot(t, [r[idx] for r in c], color=col, lw=2, label=name)
    ax.set_title("P&L decomposition, online-alpha GLFT ($)")
    ax.set_xlabel("minutes")
    ax.legend(frameon=False, ncol=2)

    ax = axes[0, 1]
    for col, mode in zip(COLORS, ("none", "microprice", "online")):
        cc = rep["alpha_compare"][mode]["curve"]
        ax.plot([r[0] / 60 for r in cc], [r[1] for r in cc], color=col, lw=2, label=f"alpha={mode}")
    ax.set_title("Same market, three alpha models: total P&L ($)")
    ax.set_xlabel("minutes")
    ax.legend(frameon=False)

    ax = axes[1, 0]
    ls = rep["latency_sweep"]
    ax.plot([r["latency_us"] for r in ls], [r["pnl_mean"] for r in ls], marker="o", color=COLORS[0], lw=2)
    ax.set_xscale("log")
    ax.axhline(0, color=MUTED, lw=1)
    ax.set_title("Latency is alpha: mean P&L vs round-trip latency")
    ax.set_xlabel("feed + order latency (µs, log)")

    ax = axes[1, 1]
    ts = rep["toxicity_sweep"]
    x = [r["toxicity"] for r in ts]
    ax.plot(x, [r["none"] for r in ts], marker="o", color=COLORS[1], lw=2, label="no alpha")
    ax.plot(x, [r["online"] for r in ts], marker="o", color=COLORS[0], lw=2, label="online alpha")
    ax.axhline(0, color=MUTED, lw=1)
    ax.set_title("Adverse selection: P&L vs informed-flow intensity")
    ax.set_xlabel("toxicity multiplier")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "backtest.png"), dpi=130)
    plt.close(fig)
