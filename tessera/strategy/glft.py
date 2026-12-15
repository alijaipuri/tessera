"""
Market maker: Avellaneda-Stoikov / Guéant-Lehalle-Fernandez-Tapia (GLFT).

Optimal quotes for a market maker with exponential utility (risk aversion γ),
mid-price volatility σ and fill intensity λ(δ) = A·exp(-κδ) at distance δ:

    c1 = (1/γ) · ln(1 + γ/κ)                                  half-spread term
    c2 = sqrt( σ²γ / (2κA) · (1 + γ/κ)^(1 + κ/γ) )            inventory-skew term

    bid = s - c1 - c2·(q + ½)          ask = s + c1 - c2·(q - ½)

where q is inventory in quote-size units and s the reference price
(GLFT 2013, "Dealing with the inventory risk"; asymptotic closed form).

What makes it production-flavoured:
  * σ, A, κ are *calibrated online* from the live feed (EW realised variance;
    log-linear fit of market-order arrival rate vs. depth reached).
  * s = mid + α where α is a short-horizon price forecast learned online by
    recursive least squares on microstructure features (L1 imbalance,
    microprice deviation, Cont-Kukanov-Stoikov order-flow imbalance, trade-flow
    imbalance), so the quotes lean away from predictable flow.
  * A toxicity gauge (one-sidedness of recent flow) widens the spread.
  * Hard inventory limits pull the side that would grow risk.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

FEATURES = ("bias", "imbalance", "micro_dev", "ofi", "trade_flow")


@dataclass
class MMParams:
    gamma: float = 0.5             # risk aversion
    quote_lots: int = 2
    max_lots: int = 25
    alpha_mode: str = "online"     # none | microprice | online
    alpha_cap: float = 1.5         # ticks
    alpha_horizon_s: float = 1.0
    use_news: bool = True          # react to public news (lead-lag jumps)
    news_decay_s: float = 0.5
    tox_widen: float = 1.0
    min_half_spread: float = 0.25  # ticks
    kappa: float | None = None     # None = calibrate online
    A: float | None = None
    sigma: float | None = None
    lot: int = 100
    tick: int = 100


class OnlineRLS:
    """Recursive least squares with exponential forgetting."""

    def __init__(self, n: int, lam: float = 0.9995, delta: float = 50.0):
        self.w = np.zeros(n)
        self.P = np.eye(n) * delta
        self.lam = lam
        self.n_updates = 0
        self.err2 = 0.0
        self.var_y = 0.0

    def predict(self, x) -> float:
        return float(self.w @ x)

    def update(self, x, y: float) -> None:
        Px = self.P @ x
        k = Px / (self.lam + x @ Px)
        e = y - self.w @ x
        self.w = self.w + k * e
        self.P = (self.P - np.outer(k, Px)) / self.lam
        self.n_updates += 1
        a = 0.01
        self.err2 = (1 - a) * self.err2 + a * e * e
        self.var_y = (1 - a) * self.var_y + a * y * y

    @property
    def r2(self) -> float:
        return 1 - self.err2 / self.var_y if self.var_y > 0 else 0.0


class GLFTMarketMaker:
    def __init__(self, params: MMParams | None = None):
        self.p = params or MMParams()
        # volatility: EW sums of squared mid changes and elapsed time (tau 30 s)
        self._s2 = 0.0
        self._dt = 0.0
        self.sigma_est = 0.6
        # fill-intensity calibration
        self._depths: deque = deque()
        self._last_fit = 0
        self._first_t = None
        self.A_est, self.kappa_est = 8.0, 1.5
        self.fit_points: list = []
        # alpha features
        self.rls = OnlineRLS(len(FEATURES))
        self._pending: deque = deque()
        self._last_sample_t = 0
        self._ofi = 0.0
        self._depth_avg = 5.0
        self._flow_signed = 0.0
        self._flow_total = 1e-9
        self._prev = None
        self._last_t = None
        self._last_mid = None
        self.state: dict = {}
        self._news: deque = deque(maxlen=32)

    # -------------------------------------------------------------- calibration
    def _fit_intensity(self, t: int) -> None:
        cutoff = t - 60_000_000_000
        d = self._depths
        while d and d[0][0] < cutoff:
            d.popleft()
        window = min(60.0, (t - self._first_t) / 1e9) if self._first_t else 0
        if len(d) < 30 or window < 5:
            return
        depths = np.fromiter((x[1] for x in d), float, len(d))
        grid = np.arange(0.5, 6.01, 0.5)
        lam = np.array([(depths >= g - 1e-9).sum() / window for g in grid])
        m = lam * window >= 3
        if m.sum() < 3:
            return
        slope, intercept = np.polyfit(grid[m], np.log(lam[m]), 1)
        self.kappa_est = float(np.clip(-slope, 0.3, 6.0))
        self.A_est = float(np.clip(math.exp(intercept), 0.5, 500.0))
        self.fit_points = [[float(g), float(l)] for g, l in zip(grid[m], lam[m])]

    # ---------------------------------------------------------------- decision
    def on_market(self, s):
        p = self.p
        if s.bid is None or s.ask is None:
            return (None, 0, None, 0)
        tick = p.tick
        t = s.t
        mid = (s.bid + s.ask) / 2 / tick
        bq, aq = s.bq / p.lot, s.aq / p.lot

        # --- volatility
        if self._last_t is not None:
            dt = (t - self._last_t) / 1e9
            if dt > 0:
                decay = math.exp(-dt / 30.0)
                dm = mid - self._last_mid
                self._s2 = self._s2 * decay + dm * dm
                self._dt = self._dt * decay + dt
                if self._dt > 1.0:
                    self.sigma_est = math.sqrt(self._s2 / self._dt)
        else:
            dt = 0.0
        self._last_t, self._last_mid = t, mid

        # --- trades: intensity samples + flow imbalance
        if self._first_t is None:
            self._first_t = t
        fdecay = math.exp(-dt / 2.0)
        self._flow_signed *= fdecay
        self._flow_total *= fdecay
        for (tt, side, worst, qty, mid_before) in s.trades:
            if mid_before is not None:
                self._depths.append((tt, abs(worst - mid_before) / tick))
            self._flow_signed += side * qty / p.lot
            self._flow_total += qty / p.lot
        if t - self._last_fit > 2_000_000_000:
            self._fit_intensity(t)
            self._last_fit = t
        tfi = self._flow_signed / self._flow_total if self._flow_total > 0.5 else 0.0
        tox = abs(tfi)

        # --- order-flow imbalance (Cont, Kukanov & Stoikov 2014)
        if self._prev is not None:
            pb, pbq, pa, paq = self._prev
            e = ((bq if s.bid >= pb else 0) - (pbq if s.bid <= pb else 0)
                 - (aq if s.ask <= pa else 0) + (paq if s.ask >= pa else 0))
            self._ofi = self._ofi * math.exp(-dt / 1.0) + e
        self._prev = (s.bid, bq, s.ask, aq)
        self._depth_avg = 0.99 * self._depth_avg + 0.01 * max(0.5, (bq + aq) / 2)
        ofi_n = max(-5.0, min(5.0, self._ofi / self._depth_avg))

        imb = (bq - aq) / (bq + aq) if bq + aq > 0 else 0.0
        micro = (s.bid * aq + s.ask * bq) / (bq + aq) / tick if bq + aq > 0 else mid
        micro_dev = micro - mid
        x = np.array([1.0, imb, micro_dev, ofi_n, tfi])

        # --- online alpha: learn E[mid(t+H) - mid(t) | x]
        H = int(p.alpha_horizon_s * 1e9)
        while self._pending and self._pending[0][0] <= t:
            _, x0, m0 = self._pending.popleft()
            self.rls.update(x0, mid - m0)
        if t - self._last_sample_t >= 100_000_000:
            self._pending.append((t + H, x, mid))
            self._last_sample_t = t

        if p.alpha_mode == "online" and self.rls.n_updates >= 50:
            alpha = self.rls.predict(x)
        elif p.alpha_mode in ("online", "microprice"):
            alpha = micro_dev
        else:
            alpha = 0.0
        alpha = max(-p.alpha_cap, min(p.alpha_cap, alpha))

        # --- public news: shift fair price by the announced jump while the book absorbs it
        for (tn, j) in s.news:
            self._news.append((tn, j))
        news_adj = 0.0
        if p.use_news:
            for (tn, j) in self._news:
                age = (t - tn) / 1e9
                if age < 5 * p.news_decay_s:
                    news_adj += j * math.exp(-age / p.news_decay_s)

        # --- GLFT quotes
        g = p.gamma
        k = p.kappa or self.kappa_est
        A = p.A or self.A_est
        sig = p.sigma or self.sigma_est
        c1 = math.log1p(g / k) / g
        c2 = math.sqrt(sig * sig * g / (2 * k * A) * (1 + g / k) ** (1 + k / g))
        q = s.position / p.lot
        half = max(c1, p.min_half_spread) * (1 + p.tox_widen * tox)
        center = mid + alpha + news_adj - c2 * q
        bid_t = center - half - 0.5 * c2
        ask_t = center + half + 0.5 * c2
        bid_px = math.floor(bid_t + 1e-9) * tick
        ask_px = math.ceil(ask_t - 1e-9) * tick
        if bid_px >= ask_px:
            ask_px = bid_px + tick
        size = p.quote_lots * p.lot
        bq_out = size if q < p.max_lots else 0
        aq_out = size if q > -p.max_lots else 0

        self.state = {
            "mid": mid, "reservation": center, "alpha": alpha, "half_spread": half,
            "c1": c1, "c2": c2, "sigma": sig, "kappa": k, "A": A, "q": q,
            "toxicity": tox, "news_adj": news_adj, "imbalance": imb, "micro_dev": micro_dev, "ofi": ofi_n,
            "trade_flow": tfi, "bid_target": bid_t, "ask_target": ask_t,
            "rls_w": dict(zip(FEATURES, (float(v) for v in self.rls.w))),
            "rls_r2": self.rls.r2, "rls_n": self.rls.n_updates,
            "fit_points": self.fit_points,
        }
        return (bid_px if bq_out else None, bq_out, ask_px if aq_out else None, aq_out)
