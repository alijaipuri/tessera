"""
Execution desk: smart order routing across live venue order books and an
Almgren–Chriss schedule calibrated on live data.

SOR: pull current depth from Bybit perp, Binance perp, Binance spot and Coinbase
spot, then fill the parent order level by level at the best *fee-inclusive*
price anywhere. Compare with sending it all to one venue.

Almgren–Chriss (2000): liquidate X over T in N slices minimising E[cost] + λ·Var.
  σ  : per-second volatility from 1-minute bars
  η  : temporary impact, fitted to the cost of walking the live book (cost ∝ rate)
  γ  : permanent impact, from Kyle's λ when the microstructure engine has it
Optimal holdings x(t) = X·sinh(κ(T−t))/sinh(κT), κ² ≈ λσ²/η.
"""
from __future__ import annotations

import json
import math
import urllib.request

import numpy as np

from ..harness import data as D

FEE_BPS = {"bybit": 5.5, "binance": 5.0, "binance_spot": 10.0, "coinbase": 60.0}
LABEL = {"bybit": "Bybit perp", "binance": "Binance perp", "binance_spot": "Binance spot", "coinbase": "Coinbase spot"}


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "tessera-exec"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read())


def depth(coin: str) -> dict:
    out = {}
    try:
        b = D.orderbook(f"{coin}USDT", 200)
        out["bybit"] = (b["bids"], b["asks"])
    except Exception:  # noqa: BLE001
        pass
    for v, url in (("binance", f"https://fapi.binance.com/fapi/v1/depth?symbol={coin}USDT&limit=500"),
                   ("binance_spot", f"https://api.binance.com/api/v3/depth?symbol={coin}USDT&limit=500")):
        try:
            d = _get(url)
            out[v] = ([(float(p), float(q)) for p, q in d["bids"]], [(float(p), float(q)) for p, q in d["asks"]])
        except Exception:  # noqa: BLE001
            pass
    try:
        d = _get(f"https://api.exchange.coinbase.com/products/{coin}-USD/book?level=2")
        out["coinbase"] = ([(float(p), float(q)) for p, q, _ in d["bids"][:500]], [(float(p), float(q)) for p, q, _ in d["asks"][:500]])
    except Exception:  # noqa: BLE001
        pass
    return out


def walk(levels, qty, side):
    """Average price for taking `qty` from one side's levels. Returns (avg, filled)."""
    rem, cost = qty, 0.0
    for p, q in levels:
        t = min(rem, q)
        cost += t * p
        rem -= t
        if rem <= 1e-12:
            break
    filled = qty - rem
    return (cost / filled if filled > 0 else float("nan")), filled


def sor(coin: str = "BTC", side: int = 1, usd: float = 1_000_000) -> dict:
    books = depth(coin)
    if not books:
        raise ValueError("no venue depth available")
    mids = {v: (b[0][0] + a[0][0]) / 2 for v, (b, a) in books.items() if b and a}
    ref = float(np.median(list(mids.values())))
    qty = usd / ref
    # merged ladder of (fee-inclusive price, raw price, qty, venue)
    ladder = []
    for v, (bids, asks) in books.items():
        f = FEE_BPS[v] * 1e-4
        lv = asks if side > 0 else bids
        for p, q in lv:
            ladder.append((p * (1 + side * f), p, q, v))
    ladder.sort(key=lambda x: x[0] * side)
    rem, cost_eff, alloc = qty, 0.0, {}
    for pe, p, q, v in ladder:
        t = min(rem, q)
        cost_eff += t * pe
        alloc[v] = alloc.get(v, 0.0) + t
        rem -= t
        if rem <= 1e-12:
            break
    routed = cost_eff / (qty - rem) if qty - rem > 0 else float("nan")
    single = {}
    for v, (bids, asks) in books.items():
        avg, filled = walk(asks if side > 0 else bids, qty, side)
        eff = avg * (1 + side * FEE_BPS[v] * 1e-4)
        single[v] = {"label": LABEL[v], "avg": avg, "filled_pct": filled / qty, "fee_bps": FEE_BPS[v],
                     "cost_bps": side * (eff / ref - 1) * 1e4 if filled >= qty * 0.999 else None,
                     "impact_bps": side * (avg / mids[v] - 1) * 1e4 if filled >= qty * 0.999 and v in mids else None,
                     "mid": mids.get(v)}
    best_single = min((x["cost_bps"] for x in single.values() if x["cost_bps"] is not None), default=None)
    rc = side * (routed / ref - 1) * 1e4
    return {"coin": coin, "side": side, "usd": usd, "qty": qty, "ref_mid": ref, "routed_cost_bps": rc,
            "filled_pct": (qty - rem) / qty, "allocation": {v: {"qty": a, "pct": a / qty, "label": LABEL[v]} for v, a in alloc.items()},
            "single_venue": single, "saving_vs_best_single_bps": (best_single - rc) if best_single is not None else None,
            "note": "Fee-inclusive taker routing over live depth snapshots; ignores latency, queue and transfer costs "
                    "between venues (spot and perp are different instruments: shown for liquidity comparison)."}


def impact_curve(coin: str) -> dict:
    """Book-walk cost (bps, ex fees) vs ticket size on Bybit, both sides averaged."""
    b = D.orderbook(f"{coin}USDT", 200)
    mid = (b["bids"][0][0] + b["asks"][0][0]) / 2
    sizes = np.geomspace(1e4, 2e7, 18)
    pts = []
    for u in sizes:
        q = u / mid
        a, fa = walk(b["asks"], q, 1)
        bb, fb = walk(b["bids"], q, -1)
        if fa >= q * 0.999 and fb >= q * 0.999:
            pts.append((u, ((a / mid - 1) + (1 - bb / mid)) / 2 * 1e4))
    return {"mid": mid, "points": pts}


def almgren_chriss(coin: str = "BTC", usd: float = 5_000_000, minutes: float = 30, n: int = 30,
                   kyle_bps_per_musd: float | None = None, risk_aversions=None) -> dict:
    k = D.klines(f"{coin}USDT", "1", 720)
    r = np.diff(np.log(k[:, 4]))
    sigma_s = float(np.std(r) / math.sqrt(60))                     # per-second, log units
    ic = impact_curve(coin)
    mid = ic["mid"]
    X = usd / mid
    T = minutes * 60.0
    tau = T / n
    # temporary impact: cost_bps(v) ≈ η'·(rate in $/s)  →  fit η on the book-walk curve, treating a slice as
    # being executed over tau seconds (rate = size / tau)
    pts = np.array(ic["points"]) if ic["points"] else np.array([[1e5, 1.0]])
    rate = pts[:, 0] / tau
    eta_bps = float(np.sum(rate * pts[:, 1]) / np.sum(rate ** 2))   # least squares through the origin
    eta = eta_bps * 1e-4 * mid * mid                                # price impact per (coin/s)  in $/coin
    gamma = (kyle_bps_per_musd or 2.0) * 1e-4 * mid / 1e6 * mid     # $/coin per coin traded
    s_px = sigma_s * mid
    risk_aversions = risk_aversions or [0, 1e-8, 3e-8, 1e-7, 3e-7, 1e-6, 3e-6, 1e-5, 3e-5]
    frontier, sched = [], None
    eta_t = eta - 0.5 * gamma * tau
    for lam in risk_aversions:
        if lam <= 0 or eta_t <= 0:
            x = X * (1 - np.arange(n + 1) / n)                      # TWAP
        else:
            kt2 = lam * s_px ** 2 / eta_t
            kappa = math.acosh(1 + 0.5 * kt2 * tau ** 2) / tau
            t = np.arange(n + 1) * tau
            x = X * np.sinh(kappa * (T - t)) / math.sinh(kappa * T)
        nk = -np.diff(x)
        e = 0.5 * gamma * X ** 2 + (eta_t / tau) * np.sum(nk ** 2)
        v = s_px ** 2 * tau * np.sum(x[1:] ** 2)
        row = {"lambda": lam, "e_cost_bps": e / usd * 1e4, "sd_cost_bps": math.sqrt(v) / usd * 1e4,
               "front_loading": float(nk[: max(1, n // 4)].sum() / X)}
        frontier.append(row)
        if sched is None and lam >= 1e-6:
            sched = {"lambda": lam, "holdings": (x / X).tolist(), "trades_usd": (nk * mid).tolist()}
    if sched is None:
        sched = {"lambda": 0, "holdings": (X * (1 - np.arange(n + 1) / n) / X).tolist(), "trades_usd": [usd / n] * n}
    return {"coin": coin, "usd": usd, "minutes": minutes, "slices": n, "mid": mid,
            "sigma_bps_per_sqrt_s": sigma_s * 1e4, "sigma_bps_over_horizon": sigma_s * math.sqrt(T) * 1e4,
            "eta_bps_per_usd_per_s": eta_bps, "gamma_bps_per_musd": kyle_bps_per_musd or 2.0,
            "gamma_source": "Kyle λ (live)" if kyle_bps_per_musd else "default 2 bp/$M",
            "impact_curve": ic["points"], "frontier": frontier, "schedule": sched,
            "twap": frontier[0]}
