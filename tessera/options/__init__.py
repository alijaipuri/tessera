"""Options & volatility desk: a live implied-volatility surface built from public option chains.

What a vol desk looks at, computed from scratch on Deribit (largest crypto options venue) with
Bybit as a fallback, no API key needed:

* Black-76 on the forward (crypto options carry no discounting on these venues), implied vol by
  safeguarded Newton, Greeks.
* A raw-SVI smile per expiry, fitted to bid/ask mid vols weighted by how tight the quote is.
* The desk grid: 10Δ / 25Δ put, ATM, 25Δ / 10Δ call vol per expiry, 25Δ risk reversal & butterfly.
* Term structure of ATM vol and forward vols between expiries.
* Static-arbitrage checks: Durrleman's g(k) for butterfly arbitrage on each fitted smile, calendar
  arbitrage between expiries (total variance must not fall), and on the raw quotes put-call
  parity, call-spread and butterfly crossings after fees.
* The market-implied (risk-neutral) density from the SVI smile (Gatheral's formula), so
  "P(BTC above X at expiry)" is a read-off, not a guess.
* Dealer gamma exposure by strike under the usual convention (dealers long calls, short puts),
  labelled as the assumption it is.
* Realized vs implied: close-to-close realized vol from hourly perp candles against 30-day ATM vol.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import time
import urllib.parse
import urllib.request

import numpy as np
from scipy.optimize import least_squares
from scipy.stats import norm

YEAR = 365.0 * 86_400
_trapz = getattr(np, "trapezoid", None) or np.trapz      # numpy 2 renamed trapz
UA = {"User-Agent": "tessera-options/1.0"}


def _get(url, params=None, timeout=12):
    """GET JSON with the standard library (no extra dependency)."""
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)
# Deribit fees: 0.03% of the underlying per option, capped at 12.5% of the option price; futures 0.05%.
OPT_FEE, OPT_CAP, FUT_FEE = 0.0003, 0.125, 0.0005


# ================================================================== Black-76
def black(F, K, T, sig, cp):
    """Undiscounted Black-76 price. cp = +1 call, -1 put. Vectorised."""
    F, K, T, sig = map(np.asarray, (F, K, T, sig))
    sq = np.maximum(sig * np.sqrt(T), 1e-12)
    d1 = (np.log(F / K) + 0.5 * sq * sq) / sq
    d2 = d1 - sq
    return cp * (F * norm.cdf(cp * d1) - K * norm.cdf(cp * d2))


def greeks(F, K, T, sig, cp):
    sq = max(sig * math.sqrt(T), 1e-12)
    d1 = (math.log(F / K) + 0.5 * sq * sq) / sq
    n1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    return {"delta": norm.cdf(d1) if cp > 0 else norm.cdf(d1) - 1,
            "gamma": n1 / (F * sq),
            "vega": F * n1 * math.sqrt(T) / 100,                       # $ per 1 vol point
            "theta": -F * n1 * sig / (2 * math.sqrt(T)) / 365}          # $ per day


def implied_vol(price, F, K, T, cp, lo=1e-4, hi=10.0):
    """Implied vol by Newton steps kept inside a bisection bracket. None if the price is outside
    no-arbitrage bounds."""
    intrinsic = max(0.0, cp * (F - K))
    upper = F if cp > 0 else K
    if not (price > intrinsic + 1e-12 and price < upper) or T <= 0:
        return None
    s = 0.6
    for _ in range(100):
        p = float(black(F, K, T, s, cp))
        if abs(p - price) < 1e-10 * max(1.0, F):
            return s
        if p > price:
            hi = s
        else:
            lo = s
        v = F * math.sqrt(T) * math.exp(-0.5 * ((math.log(F / K) + 0.5 * s * s * T) / (s * math.sqrt(T))) ** 2) / math.sqrt(2 * math.pi)
        s_new = s - (p - price) / v if v > 1e-12 else None
        s = s_new if s_new is not None and lo < s_new < hi else 0.5 * (lo + hi)
    return s if hi - lo < 1e-6 else None


# ================================================================== raw SVI
def svi_w(p, k):
    a, b, rho, m, s = p
    x = np.asarray(k) - m
    return a + b * (rho * x + np.sqrt(x * x + s * s))


def svi_g(p, k):
    """Durrleman's condition: the smile is free of butterfly arbitrage where g(k) >= 0."""
    a, b, rho, m, s = p
    k = np.asarray(k, float)
    x = k - m
    r = np.sqrt(x * x + s * s)
    w = a + b * (rho * x + r)
    w1 = b * (rho + x / r)
    w2 = b * s * s / r ** 3
    with np.errstate(divide="ignore", invalid="ignore"):
        return (1 - k * w1 / (2 * w)) ** 2 - w1 * w1 / 4 * (1 / w + 0.25) + w2 / 2


def svi_density(p, k):
    """Risk-neutral density of log-moneyness k = ln(K/F) implied by the smile (Gatheral)."""
    w = np.maximum(svi_w(p, k), 1e-12)
    d2 = -np.asarray(k) / np.sqrt(w) - np.sqrt(w) / 2
    return np.maximum(svi_g(p, k), 0) / np.sqrt(2 * np.pi * w) * np.exp(-0.5 * d2 * d2)


def fit_svi(k, iv, T, wt=None):
    """Fit raw SVI to implied vols (in vol space, weighted). Returns params and RMSE in vol points."""
    k, iv = np.asarray(k, float), np.asarray(iv, float)
    wt = np.ones_like(k) if wt is None else np.asarray(wt, float)
    wm = iv * iv * T
    sw = np.sqrt(wt / wt.mean())

    def res(p):
        w = svi_w(p, k)
        a, b, rho, m, s = p
        floor = a + b * s * math.sqrt(1 - rho * rho)                 # minimum total variance must stay >= 0
        r = (np.sqrt(np.maximum(w, 1e-10) / T) - iv) * sw
        return np.append(r, 10 * min(0.0, floor))

    best = None
    w_atm = float(np.interp(0.0, np.sort(k), wm[np.argsort(k)]))
    for rho0 in (-0.4, 0.0, 0.4):
        for s0 in (0.05, 0.2):
            x0 = [w_atm * 0.5, max(1e-3, w_atm), rho0, 0.0, s0]
            lb = [-max(1.0, wm.max()), 1e-5, -0.999, -2.0, 1e-3]
            ub = [max(1.0, wm.max()), 10.0, 0.999, 2.0, 3.0]
            try:
                r = least_squares(res, x0, bounds=(lb, ub), loss="soft_l1", f_scale=0.02, max_nfev=2000)
            except ValueError:
                continue
            if best is None or r.cost < best.cost:
                best = r
    if best is None:
        return None, None
    fit = np.sqrt(np.maximum(svi_w(best.x, k), 1e-10) / T)
    return best.x, float(np.sqrt(np.mean((fit - iv) ** 2)))


def k_for_delta(p, T, delta):
    """Log-moneyness where the smile's forward delta equals `delta` (+ call, - put)."""
    tgt = delta if delta > 0 else 1 + delta                    # put delta -0.25 <=> N(d1) = 0.75
    lo, hi = (-0.2, 4.0) if delta > 0 else (-4.0, 0.2)
    f = lambda k: norm.cdf((-k + svi_w(p, k) / 2) / math.sqrt(max(svi_w(p, k), 1e-12))) - tgt
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if f(lo) * f(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


# ================================================================== chains
def _expiry(code):
    return dt.datetime.strptime(code, "%d%b%y").replace(hour=8, tzinfo=dt.timezone.utc).timestamp()


def _deribit(coin):
    d = _get("https://www.deribit.com/api/v2/public/get_book_summary_by_currency", {"currency": coin, "kind": "option"})
    rows = []
    for x in d["result"]:
        try:
            _, d, k, cp = x["instrument_name"].split("-")
        except ValueError:
            continue
        F = x.get("underlying_price") or 0
        if not F:
            continue
        usd = lambda v: v * F if v else None
        rows.append({"name": x["instrument_name"], "exp": _expiry(d), "K": float(k), "cp": 1 if cp == "C" else -1,
                     "F": F, "bid": usd(x.get("bid_price")), "ask": usd(x.get("ask_price")),
                     "mark": usd(x.get("mark_price")), "mark_iv": (x.get("mark_iv") or 0) / 100,
                     "oi": x.get("open_interest") or 0, "vol24": x.get("volume") or 0})
    spot = None
    try:
        q = _get("https://www.deribit.com/api/v2/public/get_index_price", {"index_name": coin.lower() + "_usd"}, timeout=8)
        spot = q["result"]["index_price"]
    except Exception:  # noqa: BLE001
        pass
    return rows, spot


def _bybit(coin):
    d = _get("https://api.bybit.com/v5/market/tickers", {"category": "option", "baseCoin": coin})
    rows, spot = [], None
    for x in d["result"]["list"]:
        parts = x["symbol"].split("-")
        if len(parts) < 4:
            continue
        num = lambda v: float(v) if v not in (None, "", "0") and float(v) > 0 else None
        F = float(x["underlyingPrice"])
        spot = spot or float(x["indexPrice"])
        rows.append({"name": x["symbol"], "exp": _expiry(parts[1]), "K": float(parts[2]), "cp": 1 if parts[3] == "C" else -1,
                     "F": F, "bid": num(x["bid1Price"]), "ask": num(x["ask1Price"]), "mark": num(x["markPrice"]),
                     "mark_iv": float(x["markIv"] or 0), "oi": float(x["openInterest"] or 0), "vol24": float(x["volume24h"] or 0)})
    return rows, spot


def chain(coin="BTC"):
    errs = []
    for name, fn in (("Deribit", _deribit), ("Bybit", _bybit)):
        try:
            rows, spot = fn(coin)
            if rows:
                return name, rows, spot
        except Exception as e:  # noqa: BLE001
            errs.append(f"{name}: {e.__class__.__name__}")
    raise RuntimeError("no options venue reachable (" + "; ".join(errs) + ")")


def realized(coin="BTC"):
    """Close-to-close realized vol (annualised) from hourly perp candles."""
    try:
        r = _get("https://api.bybit.com/v5/market/kline", {"category": "linear", "symbol": coin + "USDT", "interval": "60", "limit": 721}, timeout=10)
        c = np.array([float(x[4]) for x in r["result"]["list"]][::-1])
    except Exception:  # noqa: BLE001
        return None
    if len(c) < 200:
        return None
    lr = np.diff(np.log(c))
    rv = lambda n: float(np.std(lr[-n:], ddof=1) * math.sqrt(24 * 365))
    return {"rv_1d": rv(24), "rv_7d": rv(24 * 7), "rv_30d": rv(min(len(lr), 24 * 30)), "source": "Bybit 1h perp candles"}


# ================================================================== surface
def surface(coin="BTC", now=None, data=None, rv=None):
    now = now or time.time()
    venue, rows, spot = data or chain(coin)
    rows = [r for r in rows if r["exp"] - now > 3600]                    # drop options expiring within the hour
    by_exp = {}
    for r in rows:
        by_exp.setdefault(r["exp"], []).append(r)
    slices, quotes_total = [], 0
    for exp in sorted(by_exp):
        opts = by_exp[exp]
        T = (exp - now) / YEAR
        F = float(np.median([o["F"] for o in opts]))
        pts = []
        for o in opts:
            o["T"] = T
            o["bid_iv"] = implied_vol(o["bid"], F, o["K"], T, o["cp"]) if o["bid"] else None
            o["ask_iv"] = implied_vol(o["ask"], F, o["K"], T, o["cp"]) if o["ask"] else None
            otm = (o["cp"] > 0 and o["K"] >= F) or (o["cp"] < 0 and o["K"] < F)
            if otm and o["bid_iv"] and o["ask_iv"] and o["ask_iv"] >= o["bid_iv"]:
                spread = o["ask_iv"] - o["bid_iv"]
                if spread < 0.25:
                    pts.append((math.log(o["K"] / F), 0.5 * (o["bid_iv"] + o["ask_iv"]), 1 / (0.01 + spread), o))
        quotes_total += len(opts)
        sl = {"exp": int(exp * 1000), "label": dt.datetime.fromtimestamp(exp, dt.timezone.utc).strftime("%d %b %y").upper().lstrip("0"),
              "T": T, "days": T * 365, "F": F, "n_quotes": len(opts), "n_fit": len(pts),
              "oi": float(sum(o["oi"] for o in opts))}
        if len(pts) >= 6:
            k, iv, wt, _ = zip(*pts)
            p, rmse = fit_svi(k, iv, T, wt)
            if p is not None:
                sl.update(_slice_metrics(p, T, F, k))
                sl.update({"svi": [float(x) for x in p], "rmse": rmse, "k_lo": float(min(k)), "k_hi": float(max(k))})
        sl["parity"], sl["static"] = _quote_arb(opts, F, T)
        sl["_opts"] = opts
        sl["_pts"] = pts
        slices.append(sl)
    fitted = [s for s in slices if "svi" in s]
    for a, b in zip(fitted, fitted[1:]):                                   # calendar arbitrage and forward vol
        lo, hi = max(a["k_lo"], b["k_lo"]), min(a["k_hi"], b["k_hi"])   # only where both expiries have quotes
        kk = np.linspace(lo, hi, 41) if hi > lo else np.array([0.0])
        drop = svi_w(a["svi"], kk) - svi_w(b["svi"], kk)
        b["calendar_ok"] = bool(drop.max() <= 1e-4)
        b["calendar_worst_k"] = float(kk[int(np.argmax(drop))]) if drop.max() > 1e-4 else None
        dw = b["atm"] ** 2 * b["T"] - a["atm"] ** 2 * a["T"]
        b["fwd_vol"] = math.sqrt(dw / (b["T"] - a["T"])) if dw > 0 else None
    atm30 = _interp_atm(fitted, 30)
    rv = rv if rv is not None else realized(coin)
    return {"coin": coin, "venue": venue, "t": int(now * 1000), "spot": spot, "n_quotes": quotes_total,
            "slices": [{k: v for k, v in s.items() if not k.startswith("_")} for s in slices],
            "atm30": atm30, "realized": rv,
            "vrp30": (atm30 - rv["rv_30d"]) if (atm30 and rv) else None,
            "_slices": slices}


def _slice_metrics(p, T, F, k):
    vol = lambda kk: math.sqrt(max(float(svi_w(p, kk)), 1e-12) / T)
    out = {"atm": vol(0.0)}
    for tag, d in (("p10", -0.10), ("p25", -0.25), ("c25", 0.25), ("c10", 0.10)):
        kk = k_for_delta(p, T, d)
        out[tag] = vol(kk) if kk is not None else None
        out["K_" + tag] = F * math.exp(kk) if kk is not None else None
    if out["c25"] and out["p25"]:
        out["rr25"] = out["c25"] - out["p25"]
        out["bf25"] = 0.5 * (out["c25"] + out["p25"]) - out["atm"]
    if out["c10"] and out["p10"]:
        out["rr10"] = out["c10"] - out["p10"]
    lo, hi = min(k) - 0.1, max(k) + 0.1
    g = svi_g(p, np.linspace(lo, hi, 121))
    out["butterfly_ok"] = bool(np.nanmin(g) >= -1e-6)
    out["g_min"] = float(np.nanmin(g))
    return out


def _interp_atm(fitted, days):
    """ATM vol at a constant maturity, linear in total variance."""
    if not fitted:
        return None
    T = days / 365
    ts = [s["T"] for s in fitted]
    ws = [s["atm"] ** 2 * s["T"] for s in fitted]
    if T <= ts[0]:
        return fitted[0]["atm"]
    if T >= ts[-1]:
        return fitted[-1]["atm"]
    return math.sqrt(float(np.interp(T, ts, ws)) / T)


def _fee(F, px):
    return min(OPT_FEE * F, OPT_CAP * px) if px else OPT_FEE * F


def _quote_arb(opts, F, T):
    """Executable crossings on the live quotes, after taker fees. Healthy markets show none."""
    calls = {o["K"]: o for o in opts if o["cp"] > 0}
    puts = {o["K"]: o for o in opts if o["cp"] < 0}
    par = {"checked": 0, "crossings": 0, "best_edge_usd": None, "best": None}
    for K in sorted(set(calls) & set(puts)):
        c, p = calls[K], puts[K]
        if not (c["bid"] and c["ask"] and p["bid"] and p["ask"]):
            continue
        par["checked"] += 1
        cost = _fee(F, c["ask"]) + _fee(F, p["bid"]) + FUT_FEE * F
        # buy call, sell put, sell future: locks F - K - (C_ask - P_bid)
        e1 = (F - K) - (c["ask"] - p["bid"]) - cost
        # sell call, buy put, buy future: locks (C_bid - P_ask) - (F - K)
        e2 = (c["bid"] - p["ask"]) - (F - K) - cost
        e = max(e1, e2)
        if par["best_edge_usd"] is None or e > par["best_edge_usd"]:
            par["best_edge_usd"] = e
            par["best"] = {"K": K, "trade": "buy call · sell put · sell future" if e1 >= e2 else "sell call · buy put · buy future"}
        if e > 0:
            par["crossings"] += 1
    st = {"call_spreads": 0, "butterflies": 0, "checked": 0}
    ks = sorted(k for k in calls if calls[k]["bid"] or calls[k]["ask"])
    for k1, k2 in zip(ks, ks[1:]):                                       # a lower-strike call can't be cheaper
        if calls[k1]["ask"] and calls[k2]["bid"]:
            st["checked"] += 1
            if calls[k1]["ask"] + _fee(F, calls[k1]["ask"]) + _fee(F, calls[k2]["bid"]) < calls[k2]["bid"]:
                st["call_spreads"] += 1
    for k1, k2, k3 in zip(ks, ks[1:], ks[2:]):                           # butterfly can't cost less than zero
        if abs((k2 - k1) - (k3 - k2)) > 1e-9:
            continue
        a, b, c = calls[k1], calls[k2], calls[k3]
        if a["ask"] and b["bid"] and c["ask"]:
            st["checked"] += 1
            if a["ask"] - 2 * b["bid"] + c["ask"] + _fee(F, a["ask"]) + 2 * _fee(F, b["bid"]) + _fee(F, c["ask"]) < 0:
                st["butterflies"] += 1
    return par, st


# ================================================================== views for one expiry
def smile(surf, exp_ms):
    sl = next((s for s in surf["_slices"] if s["exp"] == exp_ms), None)
    if sl is None:
        return None
    T, F = sl["T"], sl["F"]
    pts = [{"K": o["K"], "k": k, "mid": iv, "bid": o["bid_iv"], "ask": o["ask_iv"], "mark": o["mark_iv"] or None,
            "cp": "C" if o["cp"] > 0 else "P", "oi": o["oi"]} for k, iv, _, o in sl["_pts"]]
    out = {k: v for k, v in sl.items() if not k.startswith("_")}
    out["points"] = sorted(pts, key=lambda r: r["K"])
    if "svi" in sl:
        p = sl["svi"]
        lo = min(r["k"] for r in pts) - 0.05
        hi = max(r["k"] for r in pts) + 0.05
        kk = np.linspace(lo, hi, 121)
        out["curve"] = [{"K": F * math.exp(k), "iv": math.sqrt(max(float(svi_w(p, k)), 1e-12) / T)} for k in kk]
        # density in strike space and the probabilities a trader asks for
        kd = np.linspace(min(lo, -1.2), max(hi, 1.2), 801)
        dens_k = svi_density(p, kd)
        Kd = F * np.exp(kd)
        mass = float(_trapz(dens_k, kd))
        cdf = np.concatenate([[0], np.cumsum((dens_k[1:] + dens_k[:-1]) / 2 * np.diff(kd))])
        c_ = cdf / cdf[-1]
        keep = (c_ >= 0.005) & (c_ <= 0.995)
        out["density"] = [{"K": float(K), "pdf": float(d / K)} for K, d in zip(Kd[keep][::3], dens_k[keep][::3])]
        out["density_mass"] = mass
        q = lambda x: float(np.interp(x, cdf / cdf[-1], Kd))
        out["quantiles"] = {"p05": q(0.05), "p25": q(0.25), "p50": q(0.5), "p75": q(0.75), "p95": q(0.95)}
        out["_cdf"] = (Kd, cdf / cdf[-1])
        out["implied_move"] = out["atm"] * math.sqrt(T)                     # 1-sd move to expiry, fraction
    # dealer gamma exposure per strike for this expiry (convention: dealers long calls, short puts)
    gex = {}
    for o in sl["_opts"]:
        iv = o["mark_iv"] or o["bid_iv"] or o["ask_iv"]
        if not iv or not o["oi"]:
            continue
        g = greeks(F, o["K"], T, iv, o["cp"])["gamma"]
        gex[o["K"]] = gex.get(o["K"], 0) + o["cp"] * o["oi"] * g * F * F * 0.01
    out["gex"] = [{"K": k, "usd_per_1pct": v} for k, v in sorted(gex.items())]
    return out


def prob_above(sm, level):
    if not sm or "_cdf" not in sm:
        return None
    Kd, cdf = sm["_cdf"]
    return float(1 - np.interp(level, Kd, cdf))


def chain_table(surf, exp_ms):
    sl = next((s for s in surf["_slices"] if s["exp"] == exp_ms), None)
    if sl is None:
        return []
    T, F = sl["T"], sl["F"]
    rows = {}
    for o in sl["_opts"]:
        r = rows.setdefault(o["K"], {"K": o["K"]})
        side = "c" if o["cp"] > 0 else "p"
        iv = o["mark_iv"] or None
        g = greeks(F, o["K"], T, iv, o["cp"]) if iv else {}
        r[side] = {"bid": o["bid"], "ask": o["ask"], "mark": o["mark"], "iv": iv, "bid_iv": o["bid_iv"], "ask_iv": o["ask_iv"],
                   "oi": o["oi"], **g}
    return [rows[k] for k in sorted(rows)]
