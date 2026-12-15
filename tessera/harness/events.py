"""
Bar-level market events (used as trade triggers, as model features, and to split
validation results), plus the market regime label.

All causal: an event on bar t uses bars ≤ t only.
"""
from __future__ import annotations

import numpy as np

from .quant import ema, rolling_max, rolling_mean, rolling_min, rolling_std, rolling_sum

EVENTS = ["vol_spike", "range_break", "vwap_cross", "outsized_bar", "vol_jump"]
EVENT_LABEL = {"vol_spike": "Volume spike (≥3σ)", "range_break": "60-bar range break", "vwap_cross": "VWAP cross",
               "outsized_bar": "Outsized bar (≥3σ)", "vol_jump": "GARCH σ jump", "none": "No event"}
REGIMES = ["low vol · range", "low vol · trend", "normal · range", "normal · trend", "high vol · range", "high vol · trend"]


def bar_events(bars: np.ndarray, sigma: np.ndarray) -> np.ndarray:
    """(n, 5) signed event indicators: +1/-1 for directional events, 1 for unsigned ones."""
    o, h, l, c, v, to = bars[:, 1], bars[:, 2], bars[:, 3], bars[:, 4], bars[:, 5], bars[:, 6]
    n = len(c)
    lc = np.log(c)
    r = np.diff(lc, prepend=lc[0])
    s = np.maximum(sigma, 1e-9)
    lv = np.log1p(v)
    vz = (lv - rolling_mean(lv, 288)) / np.maximum(rolling_std(lv, 288), 1e-6)
    hi = np.roll(rolling_max(h, 60), 1)
    lo = np.roll(rolling_min(l, 60), 1)
    vwap = rolling_sum(to, 48) / np.maximum(rolling_sum(v, 48), 1e-12)
    above = np.sign(c - vwap)
    ev = np.zeros((n, 5))
    ev[:, 0] = vz >= 3
    ev[:, 1] = np.where(c > hi, 1, np.where(c < lo, -1, 0))
    ev[:, 2] = np.where((above != np.roll(above, 1)) & (np.roll(above, 1) != 0), above, 0)
    ev[:, 3] = np.where(np.abs(r) >= 3 * np.roll(s, 1), np.sign(r), 0)
    ev[:, 4] = s / np.maximum(np.roll(ema(s, 48), 1), 1e-12) >= 1.5
    ev[:300] = 0
    return np.nan_to_num(ev)


def regime(sig_rel: np.ndarray, er: np.ndarray) -> np.ndarray:
    """Index into REGIMES: volatility tercile × trend (efficiency ratio)."""
    v = np.where(sig_rel < 0.8, 0, np.where(sig_rel > 1.25, 2, 1))
    t = (er > 0.35).astype(int)
    out = v * 2 + t
    return np.where(np.isfinite(sig_rel) & np.isfinite(er), out, -1)


def cross_sectional_rank(mat: np.ndarray) -> np.ndarray:
    """Rank of each symbol's value across symbols at each time, scaled to [-1, 1]. mat: (S, n)."""
    S = mat.shape[0]
    out = np.full(mat.shape, np.nan)
    ok = np.isfinite(mat).all(0)
    if S < 2 or not ok.any():
        return out
    r = np.argsort(np.argsort(mat[:, ok], axis=0), axis=0)
    out[:, ok] = 2 * r / (S - 1) - 1
    return out
