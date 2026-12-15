"""
Backtest-overfitting statistics.

* PSR (Bailey & López de Prado 2012): P(true Sharpe > benchmark) given skew/kurtosis.
* DSR: PSR against the Sharpe you'd expect from the *best of N* trials of pure noise.
* MinTRL: track record needed for PSR ≥ 1-α.
* PBO via CSCV (Bailey, Borwein, López de Prado, Zhu 2015): how often the config that
  wins in-sample ranks below median out-of-sample across combinatorial splits.
* Block bootstrap CI of the Sharpe ratio.
"""
from __future__ import annotations

import itertools
import math

import numpy as np
from scipy import stats as ss

EULER = 0.5772156649


def sharpe(r: np.ndarray) -> float:
    r = r[np.isfinite(r)]
    sd = r.std(ddof=1) if len(r) > 1 else 0
    return float(r.mean() / sd) if sd > 0 else 0.0


def psr(r: np.ndarray, sr_star: float = 0.0) -> float:
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 10:
        return float("nan")
    sr = sharpe(r)
    g3, g4 = float(ss.skew(r)), float(ss.kurtosis(r, fisher=False))
    den = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))
    return float(ss.norm.cdf((sr - sr_star) * math.sqrt(n - 1) / den))


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """E[max SR] of N independent zero-skill trials whose per-period SRs have variance var_sr."""
    if n_trials < 2:
        return 0.0
    z1 = ss.norm.ppf(1 - 1 / n_trials)
    z2 = ss.norm.ppf(1 - 1 / (n_trials * math.e))
    return math.sqrt(max(var_sr, 0)) * ((1 - EULER) * z1 + EULER * z2)


def dsr(r_best: np.ndarray, all_sr: np.ndarray) -> tuple[float, float]:
    sr0 = expected_max_sharpe(len(all_sr), float(np.var(all_sr, ddof=1)) if len(all_sr) > 1 else 0.0)
    return psr(r_best, sr0), sr0


def min_trl(r: np.ndarray, sr_star: float = 0.0, alpha: float = 0.05) -> float:
    r = r[np.isfinite(r)]
    sr = sharpe(r)
    if sr <= sr_star:
        return float("inf")
    g3, g4 = float(ss.skew(r)), float(ss.kurtosis(r, fisher=False))
    z = ss.norm.ppf(1 - alpha)
    return float(1 + (1 - g3 * sr + (g4 - 1) / 4 * sr ** 2) * (z / (sr - sr_star)) ** 2)


def pbo_cscv(R: np.ndarray, S: int = 10) -> dict:
    """R: (T, N) per-period returns of N configs. S even number of blocks."""
    T, N = R.shape
    if N < 2 or T < S * 5:
        return {"pbo": None}
    blocks = np.array_split(np.arange(T), S)
    logits, pairs = [], []
    for train in itertools.combinations(range(S), S // 2):
        tr = np.concatenate([blocks[k] for k in train])
        te = np.concatenate([blocks[k] for k in range(S) if k not in train])
        sr_tr = _sr_cols(R[tr])
        sr_te = _sr_cols(R[te])
        best = int(np.argmax(sr_tr))
        rank = (ss.rankdata(sr_te)[best]) / (N + 1)
        logits.append(math.log(rank / (1 - rank)))
        pairs.append((float(sr_tr[best]), float(sr_te[best])))
    lg = np.array(logits)
    p = np.array(pairs)
    slope = float(np.polyfit(p[:, 0], p[:, 1], 1)[0]) if len(p) > 2 and np.std(p[:, 0]) > 0 else None
    return {"pbo": float(np.mean(lg <= 0)), "logits": lg.tolist(), "is_oos": p.tolist(), "n_splits": len(lg),
            "degradation_slope": slope, "p_oos_loss": float(np.mean(p[:, 1] < 0))}


def _sr_cols(R):
    sd = R.std(0, ddof=1)
    return np.where(sd > 0, R.mean(0) / np.where(sd > 0, sd, 1), 0.0)


def bootstrap_sharpe(r: np.ndarray, block: int = 24, n: int = 1000, seed: int = 0) -> tuple[float, float]:
    r = r[np.isfinite(r)]
    T = len(r)
    if T < 2 * block:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    k = int(math.ceil(T / block))
    out = []
    for _ in range(n):
        st = rng.integers(0, T - block, k)
        idx = (st[:, None] + np.arange(block)).ravel()[:T]
        out.append(sharpe(r[idx]))
    return float(np.percentile(out, 5)), float(np.percentile(out, 95))
