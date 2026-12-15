"""Market-maker accounting: P&L decomposition, markout curves and risk stats."""
from __future__ import annotations

import math
from collections import deque

MARKOUT_HORIZONS = (0.0, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0)  # seconds


class Account:
    """
    total P&L = spread capture + rebates + inventory P&L
      spread capture : edge vs. mid at the moment of each fill
      rebates        : maker rebate per share
      inventory P&L  : everything else (adverse selection + price drift on inventory)

    Markouts: for each fill, side * (mid(t+h) - fill_price) in ticks, averaged
    per share. A curve that decays from +½ spread to negative = you are being
    adversely selected.
    """

    def __init__(self, lot: int = 100, tick: int = 100, maker_rebate: float = 0.0020,
                 sample_every_s: float = 1.0):
        self.lot = lot
        self.tick = tick
        self.maker_rebate = maker_rebate
        self.position = 0
        self.cash = 0.0
        self.rebates = 0.0
        self.spread_pnl = 0.0
        self.volume = 0
        self.n_fills = 0
        self.buy_volume = 0
        self.sell_volume = 0
        self.max_abs_position = 0
        self.quotes_sent = 0
        self.fills = deque(maxlen=400)              # (t, side, price, qty)
        self._mk_queues = {h: deque() for h in MARKOUT_HORIZONS}
        self.mk_sum = {h: 0.0 for h in MARKOUT_HORIZONS}  # ticks * shares
        self.mk_qty = {h: 0 for h in MARKOUT_HORIZONS}
        self.sample_every_ns = int(sample_every_s * 1e9)
        self.next_sample = None
        self.curve: list[tuple] = []  # (t, total, spread, rebates, inventory, position, mid_px)

    # ------------------------------------------------------------------ fills
    def on_fill(self, t: int, side: int, price: int, qty: int, mid: float | None) -> None:
        self.position += side * qty
        self.cash -= side * qty * price / 10_000
        self.rebates += self.maker_rebate * qty
        if mid is not None:
            self.spread_pnl += side * (mid - price) / 10_000 * qty
        self.volume += qty
        self.n_fills += 1
        if side > 0:
            self.buy_volume += qty
        else:
            self.sell_volume += qty
        self.max_abs_position = max(self.max_abs_position, abs(self.position))
        self.fills.append((t, side, price, qty))
        for h in MARKOUT_HORIZONS:
            self._mk_queues[h].append((t + int(h * 1e9), side, price, qty))

    # ------------------------------------------------------------- marking
    def mark(self, t: int, mid: float | None) -> None:
        if mid is None:
            return
        tick = self.tick
        for h, q in self._mk_queues.items():
            while q and q[0][0] <= t:
                _, side, price, qty = q.popleft()
                self.mk_sum[h] += side * (mid - price) / tick * qty
                self.mk_qty[h] += qty
        if self.next_sample is None:
            self.next_sample = t
        if t >= self.next_sample:
            total, spread, reb, inv = self.pnl(mid)
            self.curve.append((t, total, spread, reb, inv, self.position, mid))
            self.next_sample += self.sample_every_ns * (1 + (t - self.next_sample) // self.sample_every_ns)

    def pnl(self, mid: float) -> tuple[float, float, float, float]:
        total = self.cash + self.position * mid / 10_000 + self.rebates
        inventory = total - self.spread_pnl - self.rebates
        return total, self.spread_pnl, self.rebates, inventory

    def markouts(self) -> dict[float, float]:
        return {h: (self.mk_sum[h] / self.mk_qty[h]) if self.mk_qty[h] else 0.0 for h in MARKOUT_HORIZONS}

    # ------------------------------------------------------------- stats
    def stats(self, mid: float | None) -> dict:
        total, spread, reb, inv = self.pnl(mid) if mid is not None else (0.0, 0.0, 0.0, 0.0)
        eq = [c[1] for c in self.curve]
        sharpe = 0.0
        max_dd = 0.0
        if len(eq) > 10:
            diffs = [b - a for a, b in zip(eq, eq[1:])]
            mu = sum(diffs) / len(diffs)
            var = sum((d - mu) ** 2 for d in diffs) / max(1, len(diffs) - 1)
            sd = math.sqrt(var)
            # 1-second P&L -> annualised assuming 6.5h sessions, 252 days
            if sd > 0:
                sharpe = mu / sd * math.sqrt(23_400 * 252)
            peak = -1e18
            for e in eq:
                peak = max(peak, e)
                max_dd = max(max_dd, peak - e)
        return {
            "pnl_total": total,
            "pnl_spread": spread,
            "pnl_rebates": reb,
            "pnl_inventory": inv,
            "position": self.position,
            "position_lots": self.position / self.lot,
            "max_abs_position": self.max_abs_position,
            "fills": self.n_fills,
            "volume": self.volume,
            "quotes_sent": self.quotes_sent,
            "sharpe_annualised": sharpe,
            "max_drawdown": max_dd,
            "pnl_per_share": (total / self.volume) if self.volume else 0.0,
            "markouts_ticks": self.markouts(),
        }
