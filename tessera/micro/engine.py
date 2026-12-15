"""
Live microstructure engine on top of the multi-venue hub.

Two clocks:
  * 20 ms grid: mid of every venue → cross-venue lead-lag and crossed-market scan.
  * 100 ms grid: Bybit book features (OFI, multi-level OFI, imbalance, microprice),
    trade flow, cross-venue lead returns → self-improving tick alpha (all coins)
    and the shadow market maker (one coin).

Analytics computed on demand for the terminal (cached for a few seconds):
book with liquidity walls, queue-reactive model P(next mid up | imbalance), learned
microprice, Kyle's λ, VPIN, Hawkes self-excitation per side, trade markouts by
size, realised volatility, lead-lag cross-correlation and venue basis.
"""
from __future__ import annotations

import heapq
import json
import math
import threading
import time
import urllib.request
from collections import deque

import numpy as np

from ..feeds.hub import COINS, VENUES, Hub, now_ms
from . import hawkes
from .alpha import FEATURES, TickAlpha
from .shadow import ShadowMM, ShadowParams

G = 0.02            # lead-lag grid (s)
N20 = 15000         # 5 min of 20 ms samples
N100 = 36000        # 1 h of 100 ms samples
IMB_BUCKETS = np.linspace(-1, 1, 11)
PERP_VENUES = ("bybit", "binance", "okx")          # same instrument type → a real cross is an arbitrage
TAKER_BPS = {"bybit": 5.5, "binance": 5.0, "binance_spot": 10.0, "okx": 5.0, "coinbase": 60.0}


def _ticks():
    out = {}
    try:
        req = urllib.request.Request("https://api.bybit.com/v5/market/instruments-info?category=linear&limit=1000",
                                     headers={"User-Agent": "tessera/0.3"})
        with urllib.request.urlopen(req, timeout=8) as r:
            for it in json.loads(r.read())["result"]["list"]:
                out[it["symbol"]] = float(it["priceFilter"]["tickSize"])
    except Exception:  # noqa: BLE001 - fall back to defaults
        pass
    return out


class CoinState:
    def __init__(self, coin):
        self.coin = coin
        self.prev_top = None                 # (bids5, asks5)
        self.ofi = np.zeros(5)               # accumulated since last 100 ms sample, per level
        self.prev_mid = None
        self.prev_imb = None
        self.qm_up = np.ones(len(IMB_BUCKETS) - 1)       # queue model counts (Laplace prior)
        self.qm_dn = np.ones(len(IMB_BUCKETS) - 1)
        self.qm_dmid = np.zeros(len(IMB_BUCKETS) - 1)     # EW mean of next mid change (bps) per bucket
        self.qm_n = np.zeros(len(IMB_BUCKETS) - 1)
        self.last_trade_recv = {v: 0.0 for v in VENUES}
        self.walls: dict = {}                # price -> first seen ms
        self.hawkes = {}
        self.crosses = deque(maxlen=2000)


class MicroEngine:
    def __init__(self, hub: Hub, log=None, shadow_coin: str = "SOL"):
        self.hub = hub
        self.coins = hub.coins
        self.log = log or (lambda *a: None)
        self.cs = {c: CoinState(c) for c in self.coins}
        self.ticks = {}
        self.lock = threading.RLock()
        # 20 ms grid
        self.g_t = np.zeros(N20)
        self.g_mid = np.full((len(self.coins), len(VENUES), N20), np.nan)
        self.g_i = 0
        # 100 ms grid
        self.cols = ["t", "mid", "micro", "wmid", "spread", "imb1", "imb5", "ofi1", "mlofi", "flow", "buy_n", "sell_n"]
        self.s = {c: np.full((N100, len(self.cols)), np.nan) for c in self.coins}
        self.s_i = 0
        self.alpha = {c: TickAlpha(c, log=self._log) for c in self.coins}
        self.shadow = ShadowMM(shadow_coin, ShadowParams(), log=self._log)
        self.shadow_coin = shadow_coin
        self.cache: dict = {}
        self.started = time.time()
        self.tick_time_ms = deque(maxlen=600)       # our own processing time per 100 ms tick
        hub.listeners.append(self._on_hub)

    def _log(self, level, text):
        self.log(level, text, int(time.time() * 1000))

    def start(self):
        threading.Thread(target=self._setup_and_run, name="tessera-micro", daemon=True).start()
        return self

    def _setup_and_run(self):
        self.ticks = _ticks()
        self._run()

    # ------------------------------------------------------------------ hub callback (hub thread)
    def _on_hub(self, kind, venue, coin, payload):
        if kind != "book" or venue != "bybit":
            return
        st = self.cs.get(coin)
        bk = self.hub.books[coin]
        bids = heapq.nlargest(5, bk.bids.items())
        asks = heapq.nsmallest(5, bk.asks.items())
        if len(bids) < 5 or len(asks) < 5:
            return
        if st.prev_top is not None:
            pb, pa = st.prev_top
            for k in range(5):   # Cont-Kukanov-Stoikov OFI, level by level (Xu et al. multi-level OFI)
                (b, bq), (a, aq) = bids[k], asks[k]
                (b0, bq0), (a0, aq0) = pb[k], pa[k]
                e = (bq if b >= b0 else 0.0) - (bq0 if b <= b0 else 0.0) \
                    - (aq if a <= a0 else 0.0) + (aq0 if a >= a0 else 0.0)
                st.ofi[k] += e
        st.prev_top = (bids, asks)
        mid = (bids[0][0] + asks[0][0]) / 2
        imb = (bids[0][1] - asks[0][1]) / (bids[0][1] + asks[0][1])
        if st.prev_mid is not None and mid != st.prev_mid and st.prev_imb is not None:
            j = min(len(IMB_BUCKETS) - 2, max(0, np.searchsorted(IMB_BUCKETS, st.prev_imb) - 1))
            up = mid > st.prev_mid
            st.qm_up *= 0.9995; st.qm_dn *= 0.9995
            st.qm_up[j] += up; st.qm_dn[j] += not up
            st.qm_n[j] += 1
            a = max(0.002, 1.0 / st.qm_n[j])
            st.qm_dmid[j] += a * (1e4 * (mid / st.prev_mid - 1) - st.qm_dmid[j])
        if st.prev_mid is None or mid != st.prev_mid:
            st.prev_imb = imb
        st.prev_mid = mid

    # ------------------------------------------------------------------ sampler thread
    def _run(self):
        nxt = time.time()
        k = 0
        last_cal = last_hawkes = 0.0
        while True:
            nxt += G
            try:
                self._sample20()
                k += 1
                if k % 5 == 0:
                    t0 = time.perf_counter()
                    self._sample100()
                    self.tick_time_ms.append((time.perf_counter() - t0) * 1000)
                now = time.time()
                if now - last_cal > 30:
                    last_cal = now
                    self._calibrate_shadow()
                if now - last_hawkes > 60:
                    last_hawkes = now
                    self._fit_hawkes()
            except Exception as e:  # noqa: BLE001 - keep sampling; surface the error
                self._log("error", f"micro sampler: {type(e).__name__}: {e}")
                time.sleep(1)
            time.sleep(max(0.0, nxt - time.time()))
            if time.time() - nxt > 1.0:          # fell behind (sleep/suspend): resync the clock
                nxt = time.time()

    def _mid(self, v, c):
        b = self.hub.bbo.get((v, c))
        if b is None or now_ms() - b[5] > 10_000:
            return np.nan
        return (b[0] + b[2]) / 2

    def _sample20(self):
        i = self.g_i % N20
        self.g_t[i] = time.time()
        with self.hub.lock:
            for ci, c in enumerate(self.coins):
                for vi, v in enumerate(VENUES):
                    self.g_mid[ci, vi, i] = self._mid(v, c)
                # crossed-market scan across USDT venues
                fresh = [v for v in PERP_VENUES if (v, c) in self.hub.bbo and now_ms() - self.hub.bbo[(v, c)][5] < 500]
                bb = [(self.hub.bbo[(v, c)][0], v) for v in fresh]
                aa = [(self.hub.bbo[(v, c)][2], v) for v in fresh]
                if bb and aa:
                    (b, bv), (a, av) = max(bb), min(aa)
                    if b > a and bv != av:
                        gross = (b / a - 1) * 1e4
                        self.cs[c].crosses.append((time.time(), gross, gross - TAKER_BPS[bv] - TAKER_BPS[av], bv, av))
        self.g_i += 1

    def _venue_ret(self, ci, v, lag_s):
        """log return (bps) of venue v over the last lag_s seconds on the 20 ms grid."""
        n = int(round(lag_s / G))
        if self.g_i <= n + 1:
            return np.nan
        i, j = (self.g_i - 1) % N20, (self.g_i - 1 - n) % N20
        a, b = self.g_mid[ci, VENUES.index(v), i], self.g_mid[ci, VENUES.index(v), j]
        return 1e4 * math.log(a / b) if a > 0 and b > 0 else np.nan

    def _sample100(self):
        row_i = self.s_i % N100
        t = now_ms()
        for ci, c in enumerate(self.coins):
            st = self.cs[c]
            with self.hub.lock:
                if st.prev_top is None:
                    continue
                (bids, asks) = st.prev_top
                ofi, st.ofi = st.ofi.copy(), np.zeros(5)
                trades = []
                last = st.last_trade_recv["bybit"]
                for row in reversed(self.hub.trades[("bybit", c)]):
                    if row[1] <= last:
                        break
                    trades.append(row)
                if trades:
                    st.last_trade_recv["bybit"] = trades[0][1]
                trades.reverse()
            b, bq = bids[0]; a, aq = asks[0]
            mid = (a + b) / 2
            wmid = (b * aq + a * bq) / (aq + bq)
            imb1 = (bq - aq) / (bq + aq)
            sb, sa = sum(q for _, q in bids), sum(q for _, q in asks)
            imb5 = (sb - sa) / (sb + sa)
            j = min(len(IMB_BUCKETS) - 2, max(0, np.searchsorted(IMB_BUCKETS, imb1) - 1))
            micro = mid * (1 + st.qm_dmid[j] * 1e-4) if st.qm_n[j] > 30 else wmid
            flow = sum(r[4] * r[2] * r[3] for r in trades)
            buy_n = sum(1 for r in trades if r[4] > 0); sell_n = len(trades) - buy_n
            depth = (sb + sa) / 10
            self.s[c][row_i] = [t, mid, micro, wmid, (a - b) / mid * 1e4, imb1, imb5, ofi[0] / max(depth, 1e-12),
                                ofi[1:].sum() / max(depth, 1e-12), flow, buy_n, sell_n]
            # ------- features for the tick alpha
            S = self.s[c]
            def back(n, col):
                k = (self.s_i - n) % N100
                return S[k, self.cols.index(col)]
            def summ(n, col):
                idx = [(self.s_i - q) % N100 for q in range(n)]
                v = S[idx, self.cols.index(col)]
                return np.nansum(v)
            avg_flow = np.nanmean(np.abs(S[:, 9])) if self.s_i > 50 else 1.0
            m1, m5 = back(10, "mid"), back(50, "mid")
            hw = st.hawkes
            himb = ((hw["buy"]["intensity"] - hw["sell"]["intensity"]) / (hw["buy"]["intensity"] + hw["sell"]["intensity"])
                    if "buy" in hw and "sell" in hw else 0.0)
            bin_mid, byb_mid = self._mid("binance", c), mid
            x = np.array([
                ofi[0] / max(depth, 1e-12), summ(10, "ofi1"), summ(10, "mlofi"), imb1, imb5,
                (wmid - mid) / mid * 1e4, (micro - mid) / mid * 1e4,
                summ(10, "flow") / max(avg_flow * 10, 1e-9), summ(50, "flow") / max(avg_flow * 50, 1e-9), himb,
                1e4 * math.log(mid / m1) if m1 > 0 else np.nan, 1e4 * math.log(mid / m5) if m5 > 0 else np.nan,
                (a - b) / mid * 1e4,
                self._venue_ret(ci, "binance", 0.2), self._venue_ret(ci, "binance", 1.0), self._venue_ret(ci, "okx", 1.0),
                self._venue_ret(ci, "binance_spot", 1.0), self._venue_ret(ci, "coinbase", 1.0),
                1e4 * (bin_mid / byb_mid - 1) if bin_mid > 0 else np.nan,
            ], dtype=float)
            cost = TAKER_BPS["bybit"] * 2 + (a - b) / mid * 1e4
            preds = self.alpha[c].on_tick(x, mid, cost)
            # ------- shadow market maker
            if c == self.shadow_coin and self.shadow.tick:
                self.shadow.on_trades(trades, mid)
                with self.hub.lock:
                    lv = self.hub.books[c].levels(10)
                self.shadow.on_tick(t, lv, mid, micro, preds.get(self.shadow.p.alpha_h))
        self.s_i += 1

    def _calibrate_shadow(self):
        c = self.shadow_coin
        tick = self.ticks.get(c + "USDT")
        if tick is None:
            return
        with self.hub.lock:
            tr = [r for r in self.hub.trades[("bybit", c)] if r[0] > now_ms() - 600_000]
        S = self._series(c, 600)
        mids = S[::10, 1] if len(S) else []
        mid = S[-1, 1] if len(S) else None
        if mid:
            self.shadow.calibrate(tr, [m for m in mids if np.isfinite(m)], mid, tick)

    def _fit_hawkes(self):
        for c in self.coins:
            with self.hub.lock:
                tr = [r for r in self.hub.trades[("bybit", c)] if r[0] > now_ms() - 1_800_000]
            if len(tr) < 100:
                continue
            T0, T1 = tr[0][0], tr[-1][0]
            out = {}
            for side, name in ((1, "buy"), (-1, "sell")):
                ts = np.unique(np.array([r[0] for r in tr if r[4] == side]))   # one aggressive order = one event
                f = hawkes.fit((ts - T0) / 1000.0, (T1 - T0) / 1000.0)
                if f:
                    out[name] = f
            self.cs[c].hawkes = out

    # ------------------------------------------------------------------ helpers for analytics
    def _series(self, c, n):
        n = min(n, self.s_i, N100)
        idx = [(self.s_i - n + q) % N100 for q in range(n)]
        S = self.s[c][idx]
        return S[np.isfinite(S[:, 0])]

    def _cached(self, key, ttl, fn):
        hit = self.cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        v = fn()
        self.cache[key] = (time.time(), v)
        return v

    # ------------------------------------------------------------------ analytics API
    def book(self, coin, n=25):
        with self.hub.lock:
            bids, asks = self.hub.books[coin].levels(50)
        if not bids or not asks:
            return {"coin": coin, "bids": [], "asks": []}
        st = self.cs[coin]
        sizes = np.array([q for _, q in bids + asks])
        med = float(np.median(sizes))
        mean = float(np.mean(sizes))
        mid = (bids[0][0] + asks[0][0]) / 2
        nowt = now_ms()
        walls = []
        seen = set()
        for side, lv in (("bid", bids), ("ask", asks)):
            for p, q in lv:
                if q >= 3 * mean and q >= 10 * med and q * p >= 100_000:
                    seen.add(p)
                    first = st.walls.setdefault(p, nowt)
                    walls.append({"side": side, "price": p, "qty": q, "usd": q * p, "x_mean": q / mean,
                                  "dist_bps": (p / mid - 1) * 1e4, "age_s": (nowt - first) / 1000})
        for p in list(st.walls):
            if p not in seen:
                del st.walls[p]
        qm = [{"lo": float(IMB_BUCKETS[j]), "hi": float(IMB_BUCKETS[j + 1]),
               "p_up": float(st.qm_up[j] / (st.qm_up[j] + st.qm_dn[j])), "n": float(st.qm_up[j] + st.qm_dn[j] - 2),
               "dmid_bps": float(st.qm_dmid[j])} for j in range(len(IMB_BUCKETS) - 1)]
        S = self._series(coin, 1)
        return {"coin": coin, "mid": mid, "tick": self.ticks.get(coin + "USDT"), "bids": bids[:n], "asks": asks[:n],
                "walls": sorted(walls, key=lambda w: -w["usd"])[:8], "median_level_qty": med, "queue_model": qm,
                "micro": float(S[-1, 2]) if len(S) else mid, "wmid": float(S[-1, 3]) if len(S) else mid,
                "imb1": float(S[-1, 5]) if len(S) else None, "imb5": float(S[-1, 6]) if len(S) else None}

    def flow(self, coin):
        return self._cached(("flow", coin), 3, lambda: self._flow(coin))

    def _flow(self, coin):
        with self.hub.lock:
            tr = [r for r in self.hub.trades[("bybit", coin)] if r[0] > now_ms() - 3_600_000]
        S = self._series(coin, 6000)                 # 10 min
        out = {"coin": coin, "n_trades": len(tr), "hawkes": self.cs[coin].hawkes}
        if len(S) > 100:
            t, mid = S[:, 0], S[:, 1]
            # 1-second buckets: Δmid (bps) vs signed notional ($M) → Kyle's λ
            k = 10
            m = len(S) // k * k
            dm = 1e4 * np.diff(np.log(mid[:m:k]))
            fl = S[:m, 9].reshape(-1, k).sum(1)[1:] / 1e6
            ok = np.isfinite(dm) & np.isfinite(fl)
            if ok.sum() > 30 and np.std(fl[ok]) > 0:
                beta = np.polyfit(fl[ok], dm[ok], 1)
                r = np.corrcoef(fl[ok], dm[ok])[0, 1]
                out["kyle_lambda_bps_per_musd"] = float(beta[0])
                out["kyle_r2"] = float(r * r)
                out["kyle_points"] = [[float(a), float(b)] for a, b in zip(fl[ok][-400:], dm[ok][-400:])]
            r1 = dm[np.isfinite(dm)]
            if len(r1) > 30:
                out["rv_1s_bps"] = float(np.std(r1))
                out["rv_annual"] = float(np.std(r1) * 1e-4 * math.sqrt(365 * 86400))
        if len(tr) > 200:
            # VPIN: 50 equal-volume buckets over the last hour (trade-sign classification is exact here)
            q = np.array([r[3] for r in tr]); sd = np.array([r[4] for r in tr])
            V = q.sum() / 50
            cum = np.cumsum(q)
            b = np.minimum((cum / V).astype(int), 49)
            buy = np.bincount(b, weights=q * (sd > 0), minlength=50)
            sell = np.bincount(b, weights=q * (sd < 0), minlength=50)
            out["vpin"] = float(np.mean(np.abs(buy - sell) / np.maximum(buy + sell, 1e-12)))
            out["vpin_buckets"] = (np.abs(buy - sell) / np.maximum(buy + sell, 1e-12)).round(4).tolist()
            # markouts of aggressive trades by notional bucket (mid moves in the aggressor's favour)
            if len(S) > 400:
                ts_s, mid_s = S[:, 0], S[:, 1]
                notional = np.array([r[2] * r[3] for r in tr])
                edges = [0, 1e3, 1e4, 1e5, 1e6, np.inf]
                labels = ["< $1k", "$1k–10k", "$10k–100k", "$100k–1M", "> $1M"]
                tt = np.array([r[1] for r in tr])
                i0 = np.searchsorted(ts_s, tt)
                mk = []
                for h in (1, 5, 30):
                    i1 = np.searchsorted(ts_s, tt + h * 1000)
                    valid = (i0 > 0) & (i1 < len(ts_s))
                    m0 = mid_s[np.clip(i0 - 1, 0, len(ts_s) - 1)]
                    m1 = mid_s[np.clip(i1, 0, len(ts_s) - 1)]
                    mv = sd * (m1 / m0 - 1) * 1e4
                    row = []
                    for lo, hi in zip(edges[:-1], edges[1:]):
                        sel = valid & (notional >= lo) & (notional < hi)
                        row.append({"n": int(sel.sum()), "bps": float(np.mean(mv[sel])) if sel.sum() >= 10 else None})
                    mk.append({"h": h, "rows": row})
                out["markouts"] = {"labels": labels, "by_h": mk}
        return out

    def leadlag(self, coin, window_s=300, max_lag_s=1.0):
        return self._cached(("ll", coin), 4, lambda: self._leadlag(coin, window_s, max_lag_s))

    def _leadlag(self, coin, window_s, max_lag_s):
        n = min(int(window_s / G), self.g_i, N20)
        if n < 500:
            return {"coin": coin, "ready": False}
        ci = self.coins.index(coin)
        idx = [(self.g_i - n + q) % N20 for q in range(n)]
        M = self.g_mid[ci][:, idx]
        R = np.diff(np.log(M), axis=1)
        L = int(max_lag_s / G)
        lags = np.arange(-L, L + 1)
        ref = R[VENUES.index("bybit")]
        out = {"coin": coin, "ready": True, "lags_ms": (lags * G * 1000).astype(int).tolist(), "venues": {}}
        for vi, v in enumerate(VENUES):
            if v == "bybit":
                continue
            x = R[vi]
            ok = np.isfinite(ref) & np.isfinite(x)
            a, b = np.where(ok, ref, 0.0), np.where(ok, x, 0.0)
            sa, sb = np.sqrt((a * a).sum()), np.sqrt((b * b).sum())
            if sa == 0 or sb == 0:
                continue
            cc = []
            for k in lags:        # k > 0: venue v moves first (v at t-k explains bybit at t)
                if k >= 0:
                    cc.append(float((a[k:] * b[:len(b) - k]).sum() / (sa * sb)))
                else:
                    cc.append(float((a[:k] * b[-k:]).sum() / (sa * sb)))
            cc = np.array(cc)
            pos, neg = (cc[lags > 0] ** 2).sum(), (cc[lags < 0] ** 2).sum()
            peak = int(lags[np.argmax(cc)])
            basis = 1e4 * (M[vi] / M[VENUES.index("bybit")] - 1)
            fs = self.hub.feed_status()
            lv, lb = fs[v].get("lat_p50"), fs["bybit"].get("lat_p50")
            adj = (peak * G * 1000 - (lb - lv)) if (lv == lv and lb == lb and lv is not None and lb is not None) else None
            out["venues"][v] = {"cc": cc.round(5).tolist(), "peak_lag_ms": int(peak * G * 1000), "peak_cc": float(cc.max()),
                                "feed_latency_ms": lv, "lead_ms_exchange_time": adj,
                                "llr": float(pos / neg) if neg > 0 else None,
                                "leader": v if pos > neg else "bybit",
                                "basis_bps_now": float(basis[-1]) if np.isfinite(basis[-1]) else None,
                                "basis_bps_mean": float(np.nanmean(basis)), "basis_bps_std": float(np.nanstd(basis))}
        crosses = [x for x in self.cs[coin].crosses if x[0] > time.time() - 3600]
        out["crosses"] = {"n_1h": len(crosses), "max_gross_bps": max((x[1] for x in crosses), default=None),
                          "n_net_positive": sum(1 for x in crosses if x[2] > 0),
                          "recent": [{"t": int(x[0] * 1000), "gross": x[1], "net": x[2], "buy": x[4], "sell": x[3]}
                                     for x in crosses[-10:][::-1]]}
        return out

    def series(self, coin, seconds=300, step=5):
        S = self._series(coin, int(seconds * 10))[::step]
        return {"coin": coin, "cols": self.cols, "rows": np.where(np.isfinite(S), S, None).tolist()}

    def venues(self, coin):
        rows = []
        ref = self._mid("bybit", coin)
        with self.hub.lock:
            for v in VENUES:
                b = self.hub.bbo.get((v, coin))
                if not b:
                    continue
                mid = (b[0] + b[2]) / 2
                rows.append({"venue": v, "bid": b[0], "bq": b[1], "ask": b[2], "aq": b[3], "mid": mid,
                             "spread_bps": (b[2] - b[0]) / mid * 1e4, "vs_bybit_bps": (mid / ref - 1) * 1e4 if ref > 0 else None,
                             "age_ms": now_ms() - b[5], "quote": "USD" if v == "coinbase" else "USDT"})
        usdt = [r for r in rows if r["venue"] in PERP_VENUES]
        cbbo = None
        if usdt:
            bb = max(usdt, key=lambda r: r["bid"]); aa = min(usdt, key=lambda r: r["ask"])
            cbbo = {"bid": bb["bid"], "bid_venue": bb["venue"], "ask": aa["ask"], "ask_venue": aa["venue"],
                    "spread_bps": (aa["ask"] - bb["bid"]) / ((aa["ask"] + bb["bid"]) / 2) * 1e4}
        return {"coin": coin, "rows": rows, "consolidated": cbbo}

    def status(self):
        tt = np.array(self.tick_time_ms) if self.tick_time_ms else np.array([np.nan])
        return {"uptime_s": time.time() - self.started, "samples_100ms": self.s_i, "samples_20ms": self.g_i,
                "tick_ms_p50": float(np.nanmedian(tt)), "tick_ms_p99": float(np.nanpercentile(tt, 99)),
                "feeds": self.hub.feed_status(), "shadow_coin": self.shadow_coin}
