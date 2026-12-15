"""
Univariate Hawkes process with an exponential kernel, fitted by profile likelihood.

    λ(t) = μ + α Σ_{t_i < t} exp(-β (t - t_i)),   branching ratio n = α/β

For a fixed (β, n) the MLE of μ is close to the stationary rate N(1-n)/T, so we
pin μ there and grid-search (β, n). n is the share of events triggered by
earlier events ("endogeneity" of order flow; Filimonov & Sornette 2012).
"""
from __future__ import annotations

import math

import numpy as np

try:
    from numba import njit
except ImportError:  # pragma: no cover
    def njit(*a, **k):
        return (lambda f: f) if not a or not callable(a[0]) else a[0]


@njit(cache=True)
def _loglik(t: np.ndarray, T: float, mu: float, alpha: float, beta: float) -> float:
    A = 0.0
    ll = 0.0
    comp = mu * T
    prev = 0.0
    for i in range(len(t)):
        if i > 0:
            A = math.exp(-beta * (t[i] - prev)) * (1.0 + A)
        lam = mu + alpha * A
        if lam <= 0:
            return -1e300
        ll += math.log(lam)
        comp += (alpha / beta) * (1.0 - math.exp(-beta * (T - t[i])))
        prev = t[i]
    return ll - comp


@njit(cache=True)
def _intensity_now(t: np.ndarray, T: float, mu: float, alpha: float, beta: float) -> float:
    s = 0.0
    for i in range(len(t)):
        s += math.exp(-beta * (T - t[i]))
    return mu + alpha * s


BETAS = np.logspace(-1.0, 3.0, 21)        # 0.1 … 1000 per second (crypto flow clusters at ms scale)
NS = np.linspace(0.05, 0.95, 19)


def fit(times_s: np.ndarray, T: float) -> dict | None:
    """times_s: event times in seconds from window start (sorted, de-duplicated)."""
    t = np.asarray(times_s, dtype=np.float64)
    N = len(t)
    if N < 50 or T <= 0:
        return None
    best = (-np.inf, 0.0, 0.0)
    for b in BETAS:
        for n in NS:
            mu = N * (1 - n) / T
            ll = _loglik(t, T, mu, n * b, b)
            if ll > best[0]:
                best = (ll, b, n)
    ll, b, n = best
    mu = N * (1 - n) / T
    ll0 = N * math.log(N / T) - N                 # Poisson null
    lam = _intensity_now(t, T, mu, n * b, b)
    return {"mu": mu, "beta": b, "n": n, "alpha": n * b, "events": N, "rate": N / T, "intensity": lam,
            "excitation": lam / (N / T), "lr_stat": 2 * (ll - ll0), "half_life_s": math.log(2) / b}
