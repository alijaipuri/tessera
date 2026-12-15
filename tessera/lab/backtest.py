"""
Strategy Lab: test an idea on real Bybit history *the way a risk desk would*.

Built-in families with parameter grids (every config counts as a trial), or a
user signal (CSV of timestamp,position). Positions are decided on bar close and
held from the next bar (no look-ahead). Costs: taker fee + half-spread + square-root
impact on each change of position, and funding on perps at every settlement.

Verdict: Sharpe with block-bootstrap CI, PSR, Deflated Sharpe over all trials,
MinTRL, PBO via CSCV, walk-forward (choose on past folds, trade the next fold),
cost sensitivity and break-even cost, IC decay, and capacity from the live book.
"""
from __future__ import annotations

import io
import math

import numpy as np

from ..harness import data as D
from . import stats as S

PER_YEAR = {"5": 105_120, "15": 35_040, "60": 8_760, "240": 2_190, "D": 365}


def _ema(x, n):
    a = 2 / (n + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def _roll(x, n, fn):
    out = np.full(len(x), np.nan)
    from numpy.lib.stride_tricks import sliding_window_view
    if len(x) >= n:
        out[n - 1:] = fn(sliding_window_view(x, n), axis=1)
    return out


FAMILIES = {
    "momentum": {"desc": "Time-series momentum: sign of the return over a lookback, vol-scaled.",
                 "grid": {"lookback": [12, 24, 48, 96, 168, 336]}},
    "mean_reversion": {"desc": "Fade the z-score of price vs its moving average beyond an entry threshold.",
                       "grid": {"window": [24, 48, 96, 168], "entry_z": [1.0, 1.5, 2.0]}},
    "breakout": {"desc": "Donchian channel breakout; flat on a cross of the mid-channel.",
                 "grid": {"window": [24, 48, 96, 168, 336]}},
    "ma_cross": {"desc": "Fast/slow EMA crossover.",
                 "grid": {"fast": [6, 12, 24], "slow": [48, 96, 168]}},
    "funding_carry": {"desc": "Take the side that *receives* funding when |rate| exceeds a threshold.",
                      "grid": {"threshold_bp": [0.5, 1.0, 2.0, 5.0]}},
}


def signal(family: str, p: dict, c: np.ndarray, hi: np.ndarray, lo: np.ndarray, fund: np.ndarray) -> np.ndarray:
    r = np.diff(np.log(c), prepend=np.nan)
    vol = _roll(np.nan_to_num(r), 48, np.std)
    if family == "momentum":
        L = p["lookback"]
        m = np.log(c) - np.log(np.roll(c, L))
        m[:L] = np.nan
        return np.clip(m / (vol * math.sqrt(L) + 1e-12), -1, 1)
    if family == "mean_reversion":
        W, z0 = p["window"], p["entry_z"]
        mu, sd = _roll(c, W, np.mean), _roll(c, W, np.std)
        z = (c - mu) / np.where(sd > 0, sd, np.nan)
        pos = np.zeros(len(c))
        cur = 0.0
        for i in range(len(c)):
            if not np.isfinite(z[i]):
                continue
            if cur == 0 and abs(z[i]) > z0:
                cur = -np.sign(z[i])
            elif cur != 0 and (cur * z[i] >= 0):        # back through the mean
                cur = 0.0
            pos[i] = cur
        return pos
    if family == "breakout":
        W = p["window"]
        up, dn = _roll(hi, W, np.max), _roll(lo, W, np.min)
        up, dn = np.roll(up, 1), np.roll(dn, 1)
        pos = np.zeros(len(c))
        cur = 0.0
        for i in range(W + 1, len(c)):
            if c[i] > up[i]:
                cur = 1.0
            elif c[i] < dn[i]:
                cur = -1.0
            elif cur and (c[i] - (up[i] + dn[i]) / 2) * cur < 0:
                cur = 0.0
            pos[i] = cur
        return pos
    if family == "ma_cross":
        if p["fast"] >= p["slow"]:
            return np.full(len(c), np.nan)
        return np.sign(_ema(c, p["fast"]) - _ema(c, p["slow"]))
    if family == "funding_carry":
        th = p["threshold_bp"] * 1e-4
        return np.where(fund > th, -1.0, np.where(fund < -th, 1.0, 0.0))
    raise ValueError(family)


def _grid(g: dict):
    import itertools
    keys = list(g)
    for vals in itertools.product(*[g[k] for k in keys]):
        yield dict(zip(keys, vals))


def pnl(pos: np.ndarray, c: np.ndarray, fund_settle: np.ndarray, cost_bps: float) -> tuple[np.ndarray, dict]:
    """Per-bar net returns of holding `pos` (decided at close i, held over bar i+1)."""
    pos = np.nan_to_num(pos)
    held = np.concatenate([[0.0], pos[:-1]])
    r = np.concatenate([[0.0], c[1:] / c[:-1] - 1])
    gross = held * r
    turn = np.abs(np.diff(np.concatenate([[0.0], pos])))
    tc = np.concatenate([[0.0], turn[:-1]]) * cost_bps * 1e-4
    fcost = held * fund_settle                      # long pays positive funding
    net = gross - tc - fcost
    return net, {"gross": gross, "cost": tc, "funding": fcost, "turnover": float(turn.sum()),
                 "exposure": float(np.mean(np.abs(held)))}


def load(symbol: str, interval: str, days: float):
    if interval == "5":
        b = D.history(symbol, days)
    else:
        b = D.history(symbol, days, interval=interval)
    f = D.funding_history(symbol, int(b[0, 0]))
    bar = D.BAR_MS[interval]
    settle = np.zeros(len(b))
    rate_now = np.zeros(len(b))
    if len(f):
        k = np.searchsorted(b[:, 0], f[:, 0], side="right") - 1      # settlement falls in bar k
        for kk, rt in zip(k, f[:, 1]):
            if 0 <= kk < len(b):
                settle[kk] += rt
        j = np.searchsorted(f[:, 0], b[:, 0] + bar, side="right") - 1
        rate_now[j >= 0] = f[j[j >= 0], 1]
    return b, settle, rate_now


def parse_csv(text: str, ts: np.ndarray) -> np.ndarray:
    """CSV with columns timestamp (ms, s or ISO), position in [-1, 1]. Forward-filled onto bars."""
    import datetime as dt
    rows = []
    for line in io.StringIO(text):
        parts = [p.strip() for p in line.replace(";", ",").split(",")]
        if len(parts) < 2:
            continue
        try:
            v = float(parts[1])
        except ValueError:
            continue
        t = parts[0]
        try:
            x = float(t)
            t_ms = x if x > 1e12 else x * 1000
        except ValueError:
            try:
                t_ms = dt.datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() * 1000
            except ValueError:
                continue
        rows.append((t_ms, max(-1.0, min(1.0, v))))
    if not rows:
        raise ValueError("no rows parsed: expected 'timestamp,position' lines")
    rows.sort()
    a = np.array(rows)
    k = np.searchsorted(a[:, 0], ts, side="right") - 1
    out = np.where(k >= 0, a[np.clip(k, 0, None), 1], 0.0)
    return out


def capacity(symbol: str, exposure: float, turnover_per_bar: float, bar_ms: int, vol_usd_per_bar: float,
             cost_budget_bps: float, sigma_daily_bps: float) -> dict:
    """Capital at which square-root impact eats `cost_budget_bps` per trade, and the 10% participation cap."""
    try:
        b = D.orderbook(symbol, 200)
        mid = (b["bids"][0][0] + b["asks"][0][0]) / 2
        depth_1pct = sum(p * q for p, q in b["bids"] if p >= mid * 0.99) + sum(p * q for p, q in b["asks"] if p <= mid * 1.01)
    except Exception:  # noqa: BLE001
        depth_1pct = None
    # square-root law: impact_bps ≈ Y·σ_daily·sqrt(Q/ADV) with Y = 1 → Q = ADV·(budget/σ_daily)²
    adv = vol_usd_per_bar * 86_400_000 / bar_ms
    out = {"depth_1pct_usd": depth_1pct, "adv_usd": adv, "sigma_daily_bps": sigma_daily_bps,
           "impact_budget_bps": cost_budget_bps}
    if adv > 0:
        q_max = adv * (cost_budget_bps / sigma_daily_bps) ** 2 if cost_budget_bps > 0 and sigma_daily_bps > 0 else 0
        out["ticket_at_budget_usd"] = q_max
        out["capital_at_10pct_participation"] = 0.10 * vol_usd_per_bar / max(turnover_per_bar, 1e-9)
    return out


def run(symbol: str = "BTCUSDT", interval: str = "60", days: float = 180, family: str = "momentum",
        csv: str | None = None, fee_bps: float = 5.5, spread_bps: float | None = None, folds: int = 6) -> dict:
    b, settle, rate_now = load(symbol, interval, days)
    ts, hi, lo, c = b[:, 0], b[:, 2], b[:, 3], b[:, 4]
    T = len(c)
    if T < 300:
        raise ValueError("not enough history")
    if spread_bps is None:
        try:
            ob = D.orderbook(symbol, 1)
            spread_bps = (ob["asks"][0][0] / ob["bids"][0][0] - 1) * 1e4
        except Exception:  # noqa: BLE001
            spread_bps = 1.0
    cost_bps = fee_bps + spread_bps / 2
    ppy = PER_YEAR.get(interval, 8760)
    ann = math.sqrt(ppy)
    configs, sigs = [], []
    if csv:
        configs.append({"name": "uploaded signal"})
        sigs.append(parse_csv(csv, ts))
    else:
        fam = FAMILIES[family]
        for p in _grid(fam["grid"]):
            s = signal(family, p, c, hi, lo, rate_now)
            if np.isfinite(s).sum() > T / 2:
                configs.append(p)
                sigs.append(np.nan_to_num(s))
    R = np.column_stack([pnl(s, c, settle, cost_bps)[0] for s in sigs])
    warm = 350 if interval != "D" else 60
    R = R[warm:]
    ts_w = ts[warm:]
    srs = np.array([S.sharpe(R[:, j]) for j in range(R.shape[1])])
    best = int(np.argmax(srs))
    rb = R[:, best]
    net, parts = pnl(sigs[best], c, settle, cost_bps)
    net, gross = net[warm:], parts["gross"][warm:]
    eq = np.cumprod(1 + rb)
    dd = 1 - eq / np.maximum.accumulate(eq)
    downside = rb[rb < 0].std(ddof=1) if (rb < 0).sum() > 2 else np.nan
    dsr_v, sr0 = S.dsr(rb, srs)
    lo_, hi_ = S.bootstrap_sharpe(rb, block=max(6, int(24 * 3_600_000 / D.BAR_MS[interval]) // 4))
    # walk-forward: at each fold choose the config with the best Sharpe so far, trade the next fold
    edges = np.linspace(0, len(R), folds + 2).astype(int)
    wf = []
    for k in range(1, folds + 1):
        a, b_, e = edges[0], edges[k], edges[k + 1]
        pick = int(np.argmax([S.sharpe(R[a:b_, j]) for j in range(R.shape[1])]))
        wf.append({"t0": int(ts_w[b_]), "t1": int(ts_w[e - 1]), "pick": pick, "is_sr": S.sharpe(R[a:b_, pick]) * ann,
                   "oos_sr": S.sharpe(R[b_:e, pick]) * ann, "oos_ret": float(np.prod(1 + R[b_:e, pick]) - 1)})
    wf_ret = np.concatenate([R[edges[k]:edges[k + 1], wf[k - 1]["pick"]] for k in range(1, folds + 1)])
    # cost sensitivity & break-even
    sens = []
    for cb in (0, 1, 2.5, 5, 7.5, 10, 15, 20, 30):
        n2 = pnl(sigs[best], c, settle, cb)[0][warm:]
        sens.append({"cost_bps": cb, "sharpe": S.sharpe(n2) * ann, "ret": float(np.prod(1 + n2) - 1)})
    turn_bar = parts["turnover"] / T
    gross_per_turn = float(gross.sum() / max(parts["turnover"], 1e-9) * 1e4)
    # IC decay: correlation of the position with forward returns at several horizons
    ic = []
    pos = np.nan_to_num(sigs[best])
    for hzn in (1, 2, 4, 8, 12, 24, 48):
        fwd = np.full(T, np.nan)
        fwd[:-hzn] = c[hzn:] / c[:-hzn] - 1
        ok = np.isfinite(fwd) & (np.arange(T) >= warm) & (pos != 0)
        ic.append({"h": hzn, "ic": float(np.corrcoef(pos[ok], fwd[ok])[0, 1]) if ok.sum() > 30 and np.std(pos[ok]) > 0 else None})
    vol_usd_bar = float(np.median(b[warm:, 6]))
    sig_d = float(np.nanstd(np.diff(np.log(c[warm:]))) * math.sqrt(86_400_000 / D.BAR_MS[interval]) * 1e4)
    cap = capacity(symbol, parts["exposure"], turn_bar, D.BAR_MS[interval], vol_usd_bar,
                   max(0.0, gross_per_turn - cost_bps), sig_d)
    pbo = S.pbo_cscv(R) if R.shape[1] >= 2 else {"pbo": None}
    years = len(rb) / ppy
    res = {
        "symbol": symbol, "interval": interval, "days": days, "family": family if not csv else "csv",
        "desc": FAMILIES.get(family, {}).get("desc") if not csv else "Uploaded position series",
        "n_bars": len(rb), "n_trials": len(configs), "best": configs[best], "cost_bps": cost_bps, "spread_bps": spread_bps,
        "fee_bps": fee_bps,
        "metrics": {"sharpe": srs[best] * ann, "sharpe_ci": [lo_ * ann, hi_ * ann], "sortino": float(rb.mean() / downside * ann) if downside == downside and downside > 0 else None,
                    "cagr": float(eq[-1] ** (1 / max(years, 1e-9)) - 1), "total_return": float(eq[-1] - 1),
                    "max_dd": float(dd.max()), "calmar": float((eq[-1] ** (1 / max(years, 1e-9)) - 1) / dd.max()) if dd.max() > 0 else None,
                    "hit_rate": float(np.mean(rb[rb != 0] > 0)) if (rb != 0).any() else None,
                    "turnover_per_year": turn_bar * ppy, "exposure": parts["exposure"],
                    "psr": S.psr(rb), "dsr": dsr_v, "sr0_annual": sr0 * ann,
                    "min_trl_years": S.min_trl(rb) / ppy, "track_years": years,
                    "funding_paid": float(parts["funding"][warm:].sum()), "costs_paid": float(parts["cost"][warm:].sum()),
                    "gross_bps_per_turn": gross_per_turn, "breakeven_cost_bps": max(0.0, gross_per_turn)},
        "pbo": pbo, "walk_forward": {"folds": wf, "sharpe": S.sharpe(wf_ret) * ann, "ret": float(np.prod(1 + wf_ret) - 1)},
        "cost_sensitivity": sens, "ic_decay": ic, "capacity": cap,
        "trials": [{"params": configs[j], "sharpe": srs[j] * ann} for j in range(len(configs))],
        "equity": [[int(t), float(v)] for t, v in zip(ts_w[::max(1, len(rb) // 600)], eq[::max(1, len(rb) // 600)])],
        "buy_hold": [[int(t), float(v)] for t, v in zip(ts_w[::max(1, len(rb) // 600)], (c[warm:] / c[warm])[::max(1, len(rb) // 600)])],
    }
    res["verdict"] = verdict(res)
    return S_clean(res)


def verdict(r: dict) -> dict:
    m, notes = r["metrics"], []
    ok = True
    if m["dsr"] is None or not m["dsr"] >= 0.95:
        ok = False
        notes.append(f"Deflated Sharpe {m['dsr']:.2f} < 0.95: after {r['n_trials']} trials the best Sharpe is "
                     f"not distinguishable from luck (noise would give ~{m['sr0_annual']:.2f} annualised).")
    else:
        notes.append(f"Deflated Sharpe {m['dsr']:.2f} ≥ 0.95 after {r['n_trials']} trials.")
    p = r["pbo"].get("pbo")
    if p is not None:
        if p > 0.5:
            ok = False
        notes.append(f"PBO {p:.0%}: the in-sample winner ranks below median out-of-sample in {p:.0%} of CSCV splits.")
    wf = r["walk_forward"]["sharpe"]
    notes.append(f"Walk-forward (choose on the past, trade the next fold) Sharpe {wf:+.2f}.")
    if wf <= 0:
        ok = False
    if m["min_trl_years"] != float("inf") and m["min_trl_years"] > m["track_years"]:
        ok = False
        notes.append(f"Needs {m['min_trl_years']:.1f} years of track record for 95% confidence; have {m['track_years']:.2f}.")
    notes.append(f"Break-even cost {m['breakeven_cost_bps']:.1f} bp per unit turnover vs assumed {r['cost_bps']:.1f} bp.")
    return {"pass": ok, "label": "DEPLOYABLE CANDIDATE" if ok else "DO NOT DEPLOY", "notes": notes}


def S_clean(o):
    from ..harness.report import _clean
    return _clean(o)
