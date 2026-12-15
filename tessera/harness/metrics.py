"""
Forecast scoring: proper scoring rules, calibration, discrimination, skill vs.
base rates with bootstrap intervals, and Page-Hinkley drift detection.

Only *independent* windows are used for evidence (one forecast per symbol per
H bars): consecutive forecasts share most of their future window, so counting
all of them would overstate how much we know.
"""
from __future__ import annotations

import numpy as np


def brier(p, y):
    return float(np.mean((p - y) ** 2))


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def auc(p, y):
    y = np.asarray(y)
    if y.min() == y.max():
        return float("nan")
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, p))


def reliability(p, y, bins: int = 10):
    edges = np.linspace(0, 1, bins + 1)
    k = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    out = []
    ece = 0.0
    for b in range(bins):
        m = k == b
        if m.sum():
            mp, my = float(p[m].mean()), float(y[m].mean())
            out.append({"bin": b, "p": mp, "y": my, "n": int(m.sum())})
            ece += m.sum() / len(p) * abs(mp - my)
    return out, float(ece)


def rps(P, y):
    """Ranked probability score for an ordered categorical forecast."""
    cP = np.cumsum(P, axis=1)
    cY = (np.arange(P.shape[1])[None, :] >= y[:, None]).astype(float)
    return float(np.mean(np.sum((cP - cY) ** 2, axis=1) / (P.shape[1] - 1)))


def pit_hist(P, y, bins: int = 10, seed: int = 0):
    """Randomised PIT for a categorical forecast: uniform if calibrated."""
    rng = np.random.default_rng(seed)
    yi = y.astype(int)
    cP = np.cumsum(P, axis=1)
    lo = np.where(yi > 0, cP[np.arange(len(yi)), np.maximum(yi - 1, 0)], 0.0)
    hi = cP[np.arange(len(yi)), yi]
    u = lo + rng.random(len(yi)) * (hi - lo)
    h, _ = np.histogram(u, bins=bins, range=(0, 1))
    return (h / max(1, len(u)) * bins).tolist()


def skill(score_model: float, score_ref: float) -> float:
    return 1 - score_model / score_ref if score_ref > 0 else float("nan")


def bootstrap_skill(pm, pb, y, n_boot: int = 400, seed: int = 0, cat: bool = False):
    """Brier (or RPS) skill of model vs base with a 90% bootstrap interval."""
    n = len(y)
    if n < 10:
        return float("nan"), float("nan"), float("nan")
    if cat:
        cY = (np.arange(pm.shape[1])[None, :] >= y[:, None]).astype(float)
        em = np.sum((np.cumsum(pm, 1) - cY) ** 2, 1)
        eb = np.sum((np.cumsum(pb, 1) - cY) ** 2, 1)
    else:
        em, eb = (pm - y) ** 2, (pb - y) ** 2
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    s = 1 - em[idx].mean(1) / np.maximum(eb[idx].mean(1), 1e-12)
    return float(1 - em.mean() / max(eb.mean(), 1e-12)), float(np.percentile(s, 5)), float(np.percentile(s, 95))


class PageHinkley:
    """Detects an upward shift in the mean of x (here: model log loss − base log loss)."""

    def __init__(self, delta: float = 0.005, lam: float = 3.0):
        self.delta, self.lam = delta, lam
        self.reset()

    def reset(self):
        self.n, self.mean, self.m, self.M = 0, 0.0, 0.0, 0.0
        self.alarm = False

    def update(self, x: float) -> float:
        self.n += 1
        self.mean += (x - self.mean) / self.n
        self.m += x - self.mean - self.delta
        self.M = min(self.M, self.m)
        ph = self.m - self.M
        if ph > self.lam:
            self.alarm = True
        return ph


def spearman(a, b) -> float:
    from scipy.stats import spearmanr
    if len(a) < 5:
        return float("nan")
    r = spearmanr(a, b).correlation
    return float(r) if np.isfinite(r) else float("nan")
