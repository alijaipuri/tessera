"""
Market state, labellable questions and their labels.

Every question has an objective answer that the market reveals H bars later, so
every forecast can be graded whether or not anything was traded.

  dir      2 classes  {down, up}: close[t+H] vs close[t]
  long     3 classes  {stop first, time-out, target first} for a long bracket
                      (target +RR·stop, stop −stop, H bars to resolve)
  short    3 classes  same for the mirrored short bracket
  big      2 classes  {no, yes}: |log return over H| > 1.5 σ_H
  revert   2 classes  {no, yes}: price touches EMA20 within H bars
  dist     5 classes  z = return_H / σ_H binned at (-1.5, -0.5, 0.5, 1.5)

Every answer is a full probability vector, scored with proper scoring rules.

stop = K_STOP · σ_H · close, σ_H = GARCH(1,1) 5-minute σ · sqrt(H).
"""
from __future__ import annotations

import math

import numpy as np

try:  # numba makes the recursive filters ~100x faster; pure Python fallback otherwise
    from numba import njit
except ImportError:  # pragma: no cover
    def njit(*a, **k):
        return (lambda f: f) if not (a and callable(a[0])) else a[0]

H = 12             # forecast horizon in bars (12 × 5m = 1 hour)
RR = 1.5           # bracket reward / risk
K_STOP = 1.0       # stop distance in σ_H
BIG_Z = 1.5
DIST_EDGES = np.array([-1.5, -0.5, 0.5, 1.5])
N_DIST = 5
QUESTIONS = ("dir", "long", "short", "big", "revert", "dist")
K = {"dir": 2, "long": 3, "short": 3, "big": 2, "revert": 2, "dist": 5}
EVENT = {"dir": 1, "long": 2, "short": 2, "big": 1, "revert": 1, "dist": None}   # class used for reliability / AUC
CLASS_NAMES = {"dir": ["down", "up"], "long": ["stop", "time", "target"], "short": ["stop", "time", "target"],
               "big": ["no", "yes"], "revert": ["no", "yes"], "dist": ["≪", "<", "≈", ">", "≫"]}
STOP, TIME, TARGET = 0, 1, 2
Q_LABEL = {"dir": "Direction ↑", "long": "Long bracket", "short": "Short bracket", "big": "Big move",
           "revert": "Mean reversion", "dist": "Return distribution"}

FEATURES = ["r1", "r3", "r12", "r48", "ema20", "ema50", "rsi", "range", "vwap", "mkt",
            "sig_rel", "atr_rel", "volz", "er", "hsin", "hcos"]
SIGNED = {"r1", "r3", "r12", "r48", "ema20", "ema50", "rsi", "range", "vwap", "mkt"}
MIRROR = np.array([-1.0 if f in SIGNED else 1.0 for f in FEATURES])

# Extra features available to evolved models (computed by the engine: events, funding, cross-section)
EXTRA = ["ev_volspike", "ev_rangebreak", "ev_vwapcross", "ev_outsized", "ev_voljump", "funding", "xs_r12", "xs_r48"]
EXTRA_SIGNED = {"ev_rangebreak", "ev_vwapcross", "ev_outsized", "funding", "xs_r12", "xs_r48"}
FEATURES_ALL = FEATURES + EXTRA
MIRROR_ALL = np.array([-1.0 if (f in SIGNED or f in EXTRA_SIGNED) else 1.0 for f in FEATURES_ALL])
FEATURE_GROUPS = {
    "momentum": ["r1", "r3", "r12", "r48"], "trend": ["ema20", "ema50", "vwap", "range"], "oscillator": ["rsi"],
    "market": ["mkt"], "volatility": ["sig_rel", "atr_rel", "volz", "er"], "time": ["hsin", "hcos"],
    "events": ["ev_volspike", "ev_rangebreak", "ev_vwapcross", "ev_outsized", "ev_voljump"],
    "funding": ["funding"], "cross_section": ["xs_r12", "xs_r48"],
}
BASE_GROUPS = ["momentum", "trend", "oscillator", "market", "volatility", "time"]


# ------------------------------------------------------------------ GARCH(1,1)
@njit(cache=True)
def _garch_var(r: np.ndarray, omega: float, alpha: float, beta: float, v0: float) -> np.ndarray:
    v = np.empty(len(r))
    v[0] = v0
    for i in range(1, len(r)):
        v[i] = omega + alpha * r[i - 1] * r[i - 1] + beta * v[i - 1]
    return v


def fit_garch(r: np.ndarray) -> tuple[float, float, float]:
    """MLE of GARCH(1,1) on demeaned returns (variance targeting for ω)."""
    from scipy.optimize import minimize
    r = r[np.isfinite(r)]
    r = r - r.mean()
    var = r.var()

    def nll(x):
        a, b = x
        if a < 0 or b < 0 or a + b >= 0.999:
            return 1e12
        v = _garch_var(r, var * (1 - a - b), a, b, var)
        v = np.maximum(v, 1e-14)
        return 0.5 * np.sum(np.log(v) + r * r / v)

    res = minimize(nll, x0=[0.08, 0.88], method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-3, "maxiter": 300})
    a, b = res.x
    if not res.success or a < 0 or b < 0 or a + b >= 0.999:
        a, b = 0.06, 0.92
    return float(var * (1 - a - b)), float(a), float(b)


def garch_sigma(r: np.ndarray, params) -> np.ndarray:
    """One-step-ahead σ for each bar (σ[t] uses returns up to t, i.e. forecast for t+1)."""
    omega, a, b = params
    rr = np.nan_to_num(r - np.nanmean(r))
    v = _garch_var(np.append(rr, 0.0), omega, a, b, omega / max(1e-9, 1 - a - b))
    return np.sqrt(v[1:])


# ------------------------------------------------------------------ helpers
@njit(cache=True)
def _ema(x, a):
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def ema(x: np.ndarray, n: int) -> np.ndarray:
    return _ema(np.asarray(x, dtype=np.float64), 2.0 / (n + 1))


def rolling_sum(x: np.ndarray, n: int) -> np.ndarray:
    c = np.cumsum(np.insert(x, 0, 0.0))
    out = np.full(len(x), np.nan)
    out[n - 1:] = c[n:] - c[:-n]
    return out


def rolling_mean(x, n):
    return rolling_sum(x, n) / n


def rolling_std(x, n):
    m = rolling_mean(x, n)
    m2 = rolling_mean(x * x, n)
    return np.sqrt(np.maximum(m2 - m * m, 0))


def rolling_max(x, n):
    from numpy.lib.stride_tricks import sliding_window_view
    out = np.full(len(x), np.nan)
    out[n - 1:] = sliding_window_view(x, n).max(axis=1)
    return out


def rolling_min(x, n):
    from numpy.lib.stride_tricks import sliding_window_view
    out = np.full(len(x), np.nan)
    out[n - 1:] = sliding_window_view(x, n).min(axis=1)
    return out


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    au = _ema(np.maximum(d, 0).astype(np.float64), 1.0 / n)
    ad = _ema(np.maximum(-d, 0).astype(np.float64), 1.0 / n)
    return 100 - 100 / (1 + au / np.maximum(ad, 1e-12))


# ------------------------------------------------------------------ features
def features(bars: np.ndarray, sigma: np.ndarray, mkt_close: np.ndarray | None = None) -> np.ndarray:
    """bars: [ts, o, h, l, c, v, turnover] ascending; sigma: GARCH 1-bar σ (log-return units)."""
    ts, h, l, c, v, to = bars[:, 0], bars[:, 2], bars[:, 3], bars[:, 4], bars[:, 5], bars[:, 6]
    lc = np.log(c)
    s = np.maximum(sigma, 1e-6)

    def ret(k):
        out = np.full(len(c), np.nan)
        out[k:] = lc[k:] - lc[:-k]
        return out / (s * math.sqrt(k))

    e20, e50 = ema(c, 20), ema(c, 50)
    tr = np.maximum(h - l, np.maximum(abs(h - np.roll(c, 1)), abs(l - np.roll(c, 1))))
    atr = ema(tr, 14)
    hi48, lo48 = rolling_max(h, 48), rolling_min(l, 48)
    vwap = rolling_sum(to, 48) / np.maximum(rolling_sum(v, 48), 1e-12)
    lv = np.log1p(v)
    volz = (lv - rolling_mean(lv, 288)) / np.maximum(rolling_std(lv, 288), 1e-6)
    net = np.abs(lc - np.roll(lc, 24))
    path = rolling_sum(np.abs(np.diff(lc, prepend=lc[0])), 24)
    er = net / np.maximum(path, 1e-12)
    hour = (ts / 3_600_000) % 24
    if mkt_close is not None:
        lm = np.log(mkt_close)
        mk = np.full(len(c), np.nan)
        mk[12:] = lm[12:] - lm[:-12]
        mkt = mk / (rolling_std(np.diff(lm, prepend=lm[0]), 288) * math.sqrt(12) + 1e-9)
    else:
        mkt = np.zeros(len(c))
    X = np.column_stack([
        ret(1), ret(3), ret(12), ret(48),
        (lc - np.log(e20)) / (s * math.sqrt(H)), (lc - np.log(e50)) / (s * math.sqrt(H)),
        (rsi(c) - 50) / 50,
        2 * (c - lo48) / np.maximum(hi48 - lo48, 1e-12) - 1,
        (lc - np.log(np.maximum(vwap, 1e-12))) / (s * math.sqrt(H)),
        mkt,
        s / np.maximum(rolling_mean(s, 288), 1e-9),
        atr / c / (s * math.sqrt(H)),
        volz, er, np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24),
    ])
    X[:300] = np.nan   # warm-up
    return np.clip(X, -8, 8)


# ------------------------------------------------------------------ labels
def brackets(bars: np.ndarray, sigma: np.ndarray):
    """(stop distance in price, entry anchor) per bar."""
    c = bars[:, 4]
    stop = K_STOP * sigma * math.sqrt(H) * c
    return stop, c


def labels(bars: np.ndarray, sigma: np.ndarray) -> dict:
    """Labels for every bar; NaN where the outcome is not yet known (last H bars)."""
    n = len(bars)
    h, l, c = bars[:, 2], bars[:, 3], bars[:, 4]
    stop, anchor = brackets(bars, sigma)
    from numpy.lib.stride_tricks import sliding_window_view
    out = {q: np.full(n, np.nan) for q in QUESTIONS}
    if n <= H:
        return out
    m = n - H
    fh = sliding_window_view(h[1:], H)[:m]       # highs of bars t+1..t+H
    fl = sliding_window_view(l[1:], H)[:m]
    a = anchor[:m, None]
    sd = stop[:m, None]
    first = lambda mask: np.where(mask.any(1), mask.argmax(1), H + 1)  # noqa: E731
    # long: target above, stop below; if both in the same bar assume the stop hit first
    def bracket(t_hit, s_hit):
        res = np.full(m, float(TIME))
        res[(s_hit <= H) & (s_hit <= t_hit)] = STOP
        res[(t_hit <= H) & (t_hit < s_hit)] = TARGET
        return res
    out["long"][:m] = bracket(first(fh >= a + RR * sd), first(fl <= a - sd))
    out["short"][:m] = bracket(first(fl <= a - RR * sd), first(fh >= a + sd))
    r = np.log(c[H:] / c[:m])
    sh = sigma[:m] * math.sqrt(H)
    z = r / np.maximum(sh, 1e-9)
    out["dir"][:m] = (r > 0).astype(float)
    out["big"][:m] = (np.abs(z) > BIG_Z).astype(float)
    e20 = ema(c, 20)[:m, None]
    out["revert"][:m] = ((fl <= e20) & (fh >= e20)).any(1).astype(float)
    out["dist"][:m] = np.searchsorted(DIST_EDGES, z)
    return out


def mirror_labels(y: dict) -> dict:
    """Labels of the mirrored (price-inverted) market."""
    return {"dir": 1 - y["dir"], "long": y["short"], "short": y["long"], "big": y["big"],
            "revert": y["revert"], "dist": (N_DIST - 1) - y["dist"]}


def ev_r(p, stop_frac: float, taker: float, maker: float, slip: float, time_r: float = 0.0) -> float:
    """Expected value of a bracket in R with per-outcome costs.
    p = (P stop, P time-out, P target); stop_frac = stop distance / price."""
    c_entry = taker + slip
    c_tp = (c_entry + maker) / stop_frac
    c_sl = (c_entry + taker + slip) / stop_frac
    c_to = (c_entry + taker + slip / 2) / stop_frac
    return p[TARGET] * (RR - c_tp) - p[STOP] * (1 + c_sl) + p[TIME] * (time_r - c_to)
