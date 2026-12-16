"""Pre-trade risk gateway: an independent layer every live order passes before it is sent.

Trading firms keep these controls outside the strategy, so a bug or a bad model can't argue its
way past them (the idea behind the SEC Market Access Rule 15c3-5 and SEBI's algo-trading risk
controls). The strategy has its own limits too; the gateway does not trust them.

Checks, in order (each one timed): kill switch, symbol allowlist, positive size, stale market
data, price collar against the live mid, fat-finger notional, gross exposure after the order,
order-rate throttle, duplicate order, daily loss. A daily-loss breach also trips the kill switch.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, fields

PATH = os.path.join("data", "gateway.json")


@dataclass
class Limits:
    enabled: bool = True
    max_order_notional: float = 20_000.0        # fat finger, USD
    price_collar_bps: float = 75.0              # order price vs live mid
    max_quote_age_s: float = 20.0               # refuse to trade on stale data
    max_gross_leverage: float = 3.0             # gross notional after the order / equity
    max_orders_per_min: int = 6
    dup_window_s: float = 30.0                  # same symbol + side inside this window = duplicate
    daily_loss_pct: float = 0.03                # of the day's starting equity; breach trips the kill switch


class Gateway:
    def __init__(self, path: str = PATH, on_breach=None):
        self.path = path
        self.lim = Limits()
        self.lock = threading.Lock()
        self.recent = deque(maxlen=200)
        self.sent = deque(maxlen=500)            # (t, symbol, side) of accepted orders
        self.counts = {"checked": 0, "accepted": 0, "rejected": 0, "by_check": {}}
        self.on_breach = on_breach
        self._load()

    # ---------------------------------------------------------------- config
    def _load(self):
        try:
            with open(self.path) as f:
                self.update(json.load(f), save=False)
        except (OSError, ValueError):
            pass

    def update(self, body: dict, save: bool = True) -> dict:
        with self.lock:
            for fl in fields(Limits):
                if fl.name in body:
                    v = body[fl.name]
                    cur = getattr(self.lim, fl.name)
                    v = (v in (True, "true", "1", 1)) if isinstance(cur, bool) else type(cur)(v)
                    if not isinstance(v, bool) and (not math.isfinite(v) or v < 0):
                        raise ValueError(f"{fl.name} must be a non-negative number")
                    setattr(self.lim, fl.name, v)
        if save:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            with open(self.path, "w") as f:
                json.dump(asdict(self.lim), f, indent=1)
        return asdict(self.lim)

    # ---------------------------------------------------------------- the check
    def check(self, order: dict, ctx: dict, dry_run: bool = False) -> dict:
        """order: symbol, side (+1/-1), qty, price, t_ms. ctx: killed, universe, quote {bid, ask},
        quote_age_s, equity, gross_notional, day_pnl, day_start_equity."""
        L = self.lim
        t0 = time.perf_counter_ns()
        now = order.get("t_ms") or int(time.time() * 1000)
        notional = abs(order["qty"] * order["price"])
        res = []

        def chk(name, ok, detail):
            res.append({"check": name, "ok": bool(ok), "detail": detail})

        chk("kill switch", not ctx.get("killed"), "engaged" if ctx.get("killed") else "off")
        uni = ctx.get("universe")
        chk("symbol allowlist", uni is None or order["symbol"] in uni, order["symbol"])
        chk("size", order["qty"] > 0 and math.isfinite(order["qty"]), f"qty {order['qty']:.6g}")
        age = ctx.get("quote_age_s")
        chk("market data fresh", age is not None and age <= L.max_quote_age_s,
            f"quote {age:.1f}s old (max {L.max_quote_age_s:g}s)" if age is not None else "no live quote")
        q = ctx.get("quote") or {}
        mid = (q["bid"] + q["ask"]) / 2 if q.get("bid") and q.get("ask") else None
        dev = abs(order["price"] / mid - 1) * 1e4 if mid else None
        chk("price collar", dev is not None and dev <= L.price_collar_bps,
            f"{dev:.1f}bp from mid (max {L.price_collar_bps:g}bp)" if dev is not None else "no mid to compare")
        chk("fat finger", notional <= L.max_order_notional, f"${notional:,.0f} (max ${L.max_order_notional:,.0f})")
        eq = max(ctx.get("equity") or 0.0, 1e-9)
        lev = (ctx.get("gross_notional", 0.0) + notional) / eq
        chk("gross exposure", lev <= L.max_gross_leverage, f"{lev:.2f}× equity after the order (max {L.max_gross_leverage:g}×)")
        with self.lock:
            last_min = sum(1 for t, _, _ in self.sent if now - t < 60_000)
            dup = any(s == order["symbol"] and sd == order["side"] and now - t < L.dup_window_s * 1000 for t, s, sd in self.sent)
        chk("order throttle", last_min < L.max_orders_per_min, f"{last_min} sent in the last minute (max {L.max_orders_per_min})")
        chk("duplicate order", not dup, "same symbol & side within " + f"{L.dup_window_s:g}s" if dup else "none")
        floor = -L.daily_loss_pct * (ctx.get("day_start_equity") or eq)
        day = ctx.get("day_pnl", 0.0)
        loss_ok = day > floor
        chk("daily loss", loss_ok, f"day P&L ${day:,.2f} (floor ${floor:,.2f})")
        ok = all(r["ok"] for r in res) or not L.enabled
        us = (time.perf_counter_ns() - t0) / 1000
        out = {"t": now, "symbol": order["symbol"], "side": order["side"], "notional": notional, "price": order["price"],
               "ok": ok, "enforced": L.enabled, "checks": res, "failed": [r["check"] for r in res if not r["ok"]],
               "latency_us": us, "dry_run": dry_run}
        if dry_run:
            return out
        with self.lock:
            self.counts["checked"] += 1
            self.counts["accepted" if ok else "rejected"] += 1
            for f in out["failed"]:
                self.counts["by_check"][f] = self.counts["by_check"].get(f, 0) + 1
            self.recent.appendleft(out)
            if ok:
                self.sent.append((now, order["symbol"], order["side"]))
        if not loss_ok and L.enabled and self.on_breach:
            self.on_breach("daily loss limit breached at the risk gateway")
        return out

    def status(self) -> dict:
        with self.lock:
            lat = [r["latency_us"] for r in self.recent]
            return {"limits": asdict(self.lim), "counts": json.loads(json.dumps(self.counts)),
                    "recent": list(self.recent)[:40],
                    "latency_us_p50": sorted(lat)[len(lat) // 2] if lat else None,
                    "latency_us_max": max(lat) if lat else None}
