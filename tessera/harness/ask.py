"""
ASK: an on-demand forecast for *any* Bybit USDT perpetual, not just the traded
universe. Features are scale-free (σ-normalised), so the pooled models apply to a
new symbol; base rates come from the symbol's own trailing labels (shrunk to the
pooled rate). Each call also runs consistency probes on the answer:

* repeat: ask the same model twice → identical probabilities (determinism)
* mirror: the model's answer on the price-mirrored state, flipped back
* nested brackets: P(long target) ≤ P(short stop) and vice versa
"""
from __future__ import annotations

import math

import numpy as np

from . import data as D
from .events import EVENT_LABEL, EVENTS, REGIMES, bar_events, regime
from .models import blend
from .quant import (CLASS_NAMES, H, K, K_STOP, QUESTIONS, Q_LABEL, RR, STOP, TARGET, ev_r, features, fit_garch,
                    garch_sigma, labels)


def ask(h, symbol: str, models: dict, lock) -> dict:
    symbol = symbol.upper()
    if not symbol.endswith("USDT"):
        symbol += "USDT"
    bars = D.klines(symbol, "5", 1000)
    if len(bars) < 400:
        raise ValueError(f"{symbol}: not enough 5m history on Bybit")
    now_ms = bars[-1, 0] + 300_000
    import time
    if now_ms > time.time() * 1000:
        bars = bars[:-1]                                     # drop the forming bar
    mk = D.klines(h.mkt, "5", 1000)
    mk = mk[np.searchsorted(mk[:, 0], bars[:, 0]).clip(0, len(mk) - 1)]
    r = np.diff(np.log(bars[:, 4]), prepend=np.nan)
    g = fit_garch(r[1:600])
    sig = garch_sigma(r, g)
    X0 = features(bars, sig, mk[:, 4])
    EV = bar_events(bars, sig)
    fr = D.funding_history(symbol, int(bars[0, 0]))
    fz = np.zeros(len(bars))
    if len(fr):
        k = np.searchsorted(fr[:, 0], bars[:, 0] + 300_000, side="right") - 1
        fz[k >= 0] = np.clip(fr[k[k >= 0], 1] / 1e-4, -8, 8)
    # cross-sectional rank of r12 / r48 against the universe at the latest common bar
    with lock:
        t = h.n_processed
        uni = {s: (h.X[s][t, 2], h.X[s][t, 3]) for s in h.syms if s != symbol}
        pooled_B = {q: np.nanmean(h.B[q][:, t], 0) for q in QUESTIONS}
        weights = {m: dict(h.weights[m]) for m in models}
    xs = []
    for j, col in ((0, 2), (1, 3)):
        vals = np.array([v[j] for v in uni.values()] + [X0[-1, col]])
        rk = np.argsort(np.argsort(vals))[-1]
        xs.append(2 * rk / max(len(vals) - 1, 1) - 1)
    x = np.concatenate([X0[-1], EV[-1], [fz[-1]], xs])[None, :]
    # the symbol's own trailing base rates (matured labels only), shrunk to pooled
    Y = labels(bars, sig)
    B = {}
    for q in QUESTIONS:
        y = Y[q][:-H]
        y = y[np.isfinite(y)][-2016:].astype(int)
        cnt = np.bincount(y, minlength=K[q])
        B[q] = (cnt + 20 * pooled_B[q]) / (len(y) + 20)
    out = {"symbol": symbol, "t": int(bars[-1, 0]), "price": float(bars[-1, 4]), "in_universe": symbol in h.syms,
           "sigma_bar": float(sig[-1]), "models": {}, "base": {q: B[q].tolist() for q in QUESTIONS},
           "classes": CLASS_NAMES, "labels": Q_LABEL,
           "events": [EVENT_LABEL[EVENTS[k]] for k in range(len(EVENTS)) if EV[-1, k] != 0],
           "regime": REGIMES[regime(X0[-1:, 10], X0[-1:, 13])[0]] if np.isfinite(X0[-1, 10]) else None,
           "funding_bp": float(fz[-1])}
    sf = K_STOP * sig[-1] * math.sqrt(H)
    out["levels"] = {"stop_dist": sf * out["price"], "long": [out["price"] * (1 - sf), out["price"] * (1 + RR * sf)],
                     "short": [out["price"] * (1 + sf), out["price"] * (1 - RR * sf)]}
    cfg = h.cfg
    for m, qm in models.items():
        P1, gap = qm.predict(x)
        P2, _ = qm.predict(x)
        rep = max(float(np.nanmax(np.abs(P1[q] - P2[q]))) for q in QUESTIONS)
        C = {q: blend(P1[q], B[q][None, :], weights[m].get(q, 0.5))[0] for q in QUESTIONS}
        evl = ev_r(C["long"], sf, cfg.taker_fee, cfg.maker_fee, cfg.slippage)
        evs = ev_r(C["short"], sf, cfg.taker_fee, cfg.maker_fee, cfg.slippage)
        nested = bool(C["long"][TARGET] <= C["short"][STOP] + 0.01 and C["short"][TARGET] <= C["long"][STOP] + 0.01)
        out["models"][m] = {"raw": {q: P1[q][0].tolist() for q in QUESTIONS}, "cal": {q: C[q].tolist() for q in QUESTIONS},
                            "ev_long": evl, "ev_short": evs,
                            "probes": {"repeat_max_diff": rep, "mirror_gap": float(gap[0]), "nested_ok": nested}}
    return out
