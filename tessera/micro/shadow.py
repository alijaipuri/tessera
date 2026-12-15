"""
Shadow market maker on a *real* order book.

GLFT quotes are computed every 100 ms from the live Bybit book and posted into a
simulated queue that is matched against the real trade tape:

* Joining an existing price level puts us at the back of its queue (queue ahead
  = displayed size when we post). Improving the price starts a new level (queue 0).
* A real trade at our price first consumes the queue ahead, then fills us; a trade
  through our price fills us completely. Size decreases at our level that are not
  explained by trades are cancellations, assumed to be spread uniformly through
  the queue, so a proportional share of them sits ahead of us.
* Orders reach the book after a configurable latency, and re-quoting (price
  change) loses queue priority.
* A (fill-intensity) A·exp(-κδ) is calibrated every 30 s from where real market
  orders reached, and σ from 1-second mid returns.

P&L is decomposed into spread capture (fill vs mid at fill), inventory P&L, and
fees, with fill markouts at 1 s / 5 s / 30 s to measure adverse selection.
Nothing is sent to any venue.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass


@dataclass
class ShadowParams:
    gamma: float = 0.1            # risk aversion (per unit of q in quote sizes)
    quote_usd: float = 2000.0     # quote size in USDT
    max_q: int = 5                # inventory limit in quote sizes
    latency_ms: float = 150.0     # order entry latency (≈ measured feed latency from here)
    maker_fee_bps: float = 2.0    # Bybit VIP0 maker fee; set negative for a rebate tier
    use_alpha: bool = True        # lean the reference price on the tick-alpha forecast
    alpha_h: float = 5.0


class _Order:
    __slots__ = ("side", "price", "qty", "queue", "live_at", "level_seen")

    def __init__(self, side, price, qty, queue, live_at, level_seen):
        self.side, self.price, self.qty, self.queue, self.live_at, self.level_seen = side, price, qty, queue, live_at, level_seen


class ShadowMM:
    def __init__(self, coin: str, params: ShadowParams | None = None, log=None):
        self.coin = coin
        self.p = params or ShadowParams()
        self.log = log or (lambda *a: None)
        self.reset()

    def reset(self):
        self.orders: dict[int, _Order | None] = {1: None, -1: None}
        self.q = 0.0                       # inventory in coin
        self.cash = 0.0
        self.fees = 0.0
        self.spread_pnl = 0.0
        self.fills = deque(maxlen=3000)    # (t, side, price, qty, mid_at_fill, marks{})
        self.pending_marks = deque()
        self.curve = deque(maxlen=6000)
        self.A, self.kappa, self.sigma = 1.0, 1.0, 0.0
        self.tick = None
        self.quotes = None
        self.n_requotes = 0
        self.volume = 0.0
        self.t0 = None

    # ----------------------------------------------------------------- calibration
    def calibrate(self, trades, mids_1s, mid, tick):
        """trades: recent (t, recv, px, qty, side); mids_1s: 1-second mid series."""
        self.tick = tick
        if len(mids_1s) > 30:
            r = [math.log(mids_1s[i] / mids_1s[i - 1]) for i in range(1, len(mids_1s)) if mids_1s[i - 1] > 0]
            self.sigma = (sum(x * x for x in r) / max(1, len(r))) ** 0.5 * mid      # price units per √s
        if len(trades) < 100 or not mid:
            return
        T = max(1.0, (trades[-1][0] - trades[0][0]) / 1000)
        # depth reached (in ticks from the mid at the time) → arrival rate per side
        depth = [abs(px - mid) / tick for _, _, px, _, _ in trades]
        ks = [0.5, 1, 2, 3, 5, 8, 12]
        lam = [(sum(1 for d in depth if d >= k) / 2) / T for k in ks]
        pts = [(k, math.log(l)) for k, l in zip(ks, lam) if l > 0]
        if len(pts) >= 3:
            n = len(pts); sx = sum(p[0] for p in pts); sy = sum(p[1] for p in pts)
            sxx = sum(p[0] ** 2 for p in pts); sxy = sum(p[0] * p[1] for p in pts)
            slope = (n * sxy - sx * sy) / max(1e-12, n * sxx - sx * sx)
            self.kappa = max(0.05, -slope)
            self.A = math.exp((sy - slope * sx) / n)

    # ----------------------------------------------------------------- quoting
    def target_quotes(self, mid, micro, alpha_bps):
        p, tick = self.p, self.tick
        if not tick or not mid:
            return None
        unit = p.quote_usd / mid
        q = self.q / unit                          # inventory in quote units
        g, k, A = p.gamma, self.kappa, self.A
        sig = self.sigma / tick                    # σ in ticks per √s
        c1 = (1 / g) * math.log(1 + g / k)
        c2 = math.sqrt(max(1e-12, sig * sig * g / (2 * k * A) * (1 + g / k) ** (1 + k / g)))
        ref = micro + (alpha_bps * 1e-4 * mid if p.use_alpha and alpha_bps is not None else 0.0)
        bid = ref - tick * (c1 + c2 * (q + 0.5))
        ask = ref + tick * (c1 - c2 * (q - 0.5))
        bid = math.floor(bid / tick) * tick
        ask = math.ceil(ask / tick) * tick
        bb, ba = self._best
        bid = min(bid, ba - tick)                  # post-only: never cross
        ask = max(ask, bb + tick)
        out = {1: bid if q < p.max_q else None, -1: ask if q > -p.max_q else None}
        self.quotes = {"bid": out[1], "ask": out[-1], "ref": ref, "c1": c1, "c2": c2, "q_units": q}
        return out

    def on_tick(self, t_ms, book_levels, mid, micro, alpha_bps):
        """Every 100 ms: re-quote (book_levels = (bids, asks) as lists of (px, qty))."""
        if self.t0 is None:
            self.t0 = t_ms
        bids, asks = book_levels
        if not bids or not asks:
            return
        self._best = (bids[0][0], asks[0][0])
        self._lvl = {**{p: q for p, q in bids}, **{p: q for p, q in asks}}
        tq = self.target_quotes(mid, micro, alpha_bps)
        if tq is None:
            return
        unit = self.p.quote_usd / mid
        for side in (1, -1):
            o, px = self.orders[side], tq[side]
            if px is None:
                self.orders[side] = None
                continue
            if o is not None and abs(o.price - px) < 1e-12:
                # same price: update cancellations at our level (proportional share is ahead of us)
                cur = self._lvl.get(px, 0.0)
                if t_ms >= o.live_at and o.level_seen > 0 and cur < o.level_seen:
                    o.queue = max(0.0, o.queue - (o.level_seen - cur) * (o.queue / o.level_seen))
                o.level_seen = cur
                continue
            queue = self._lvl.get(px, 0.0)         # join the back of the queue (0 if a new level)
            self.orders[side] = _Order(side, px, unit, queue, t_ms + self.p.latency_ms, queue)
            self.n_requotes += 1
        self._mark(t_ms, mid)
        self.curve.append((t_ms, self.cash + self.q * mid, self.q * mid))

    def on_trades(self, rows, mid):
        """rows: (t, recv, px, qty, aggressor_side)."""
        for t, recv, px, qty, agg in rows:
            o = self.orders.get(-agg)              # a buy aggressor hits our ask (side -1)
            if o is None or recv < o.live_at:
                continue
            through = (agg > 0 and px > o.price) or (agg < 0 and px < o.price)
            at = abs(px - o.price) < 1e-12
            if not (through or at):
                continue
            if at:
                take = qty - o.queue
                o.queue = max(0.0, o.queue - qty)
                if take <= 0:
                    continue
                fill = min(o.qty, take)
            else:
                fill = o.qty
            self._fill(t, o, fill, mid)

    def _fill(self, t, o, qty, mid):
        side = o.side
        self.q += side * qty
        self.cash -= side * qty * o.price
        fee = self.p.maker_fee_bps * 1e-4 * qty * o.price
        self.cash -= fee
        self.fees += fee
        self.volume += qty * o.price
        self.spread_pnl += side * (mid - o.price) * qty
        rec = {"t": t, "side": side, "price": o.price, "qty": qty, "mid": mid, "m1": None, "m5": None, "m30": None}
        self.fills.append(rec)
        self.pending_marks.append(rec)
        o.qty -= qty
        if o.qty <= 1e-12:
            self.orders[side] = None

    def _mark(self, t, mid):
        for rec in self.pending_marks:
            dt = t - rec["t"]
            for k, s in (("m1", 1000), ("m5", 5000), ("m30", 30000)):
                if rec[k] is None and dt >= s:
                    rec[k] = rec["side"] * (mid - rec["price"]) / rec["price"] * 1e4     # bps in our favour
        while self.pending_marks and self.pending_marks[0]["m30"] is not None:
            self.pending_marks.popleft()

    def report(self, mid):
        fl = list(self.fills)

        def avg(k):
            v = [f[k] for f in fl if f[k] is not None]
            return sum(v) / len(v) if v else None
        eq = self.cash + self.q * mid if mid else self.cash
        hrs = (self.curve[-1][0] - self.t0) / 3.6e6 if self.curve and self.t0 else 0
        return {"coin": self.coin, "params": self.p.__dict__, "pnl": eq, "inventory": self.q,
                "inventory_usd": self.q * (mid or 0), "spread_pnl": self.spread_pnl, "fees": self.fees,
                "inventory_pnl": eq - self.spread_pnl + self.fees, "fills": len(fl), "volume": self.volume,
                "pnl_bps_volume": eq / self.volume * 1e4 if self.volume else None,
                "markout_1s": avg("m1"), "markout_5s": avg("m5"), "markout_30s": avg("m30"),
                "A": self.A, "kappa": self.kappa, "sigma_ticks": self.sigma / self.tick if self.tick else None,
                "quotes": self.quotes, "requotes": self.n_requotes, "hours": hrs,
                "orders": {("bid" if s > 0 else "ask"): ({"price": o.price, "queue_ahead": o.queue, "qty": o.qty}
                                                         if o else None) for s, o in self.orders.items()},
                "recent_fills": fl[-30:][::-1],
                "curve": [[c[0], round(c[1], 4), round(c[2], 2)] for c in list(self.curve)[::max(1, len(self.curve) // 600)]]}
