"""
Agent-based exchange simulator.

A latent fair value follows a jump-diffusion. Around it trade four populations:

  liquidity providers  - post limit orders at a geometric distance from fair
                         value (sometimes marketable, which drags the book)
  cancellers           - every resting order has a constant cancel hazard
  noise takers         - random market orders
  informed takers      - see fair value, sweep stale liquidity priced on the
                         wrong side of it (the source of adverse selection)

Your strategy sits inside the *same* L3 book: its orders have real queue
position, get filled only when flow trades through the queue ahead of them,
and every market-data observation / order action pays a configurable latency.
Every book event is also encoded as NASDAQ ITCH 5.0, so the session can be
replayed by the feed handler exactly as a real exchange feed.
"""
from __future__ import annotations

import heapq
import math
import random
import time
from collections import deque
from dataclasses import dataclass, field

from ..book import BUY, SELL, OrderBook
from ..itch.protocol import (END_OF_MARKET, END_OF_MESSAGES, START_OF_MARKET,
                             START_OF_MESSAGES, ItchWriter, pad_symbol)

MM = 1             # owner id of our strategy
OPEN_NS = 34_200 * 1_000_000_000  # 09:30:00


@dataclass
class MarketConfig:
    symbol: str = "QNTM"
    tick: int = 100              # $0.01 in ITCH Price(4) units
    lot: int = 100
    start_price: float = 50.00
    sigma: float = 0.4           # private fair-value diffusion, ticks / sqrt(second)
    jump_rate: float = 0.3       # public news events per second
    jump_ticks: float = 1.2      # mean |news jump| in ticks
    limit_rate: float = 120.0    # LP orders / s
    cancel_hazard: float = 0.5   # per resting order / s
    market_rate: float = 10.0    # noise market orders / s
    informed_rate: float = 6.0   # informed decisions / s
    toxicity: float = 1.0        # multiplier on informed_rate (regime knob)
    leak_window_s: float = 1.0   # informed traders learn news this long before it is public
    depth_p: float = 0.35        # geometric parameter of LP distance from fair value
    aggressive_prob: float = 0.05
    lp_info: float = 0.35        # how far LPs lean from the visible mid toward fair value
    n_snipers: int = 3           # latency-arb traders racing on public news
    sniper_latency_us: float = 300.0  # their mean reaction time
    seed: int = 7


@dataclass
class LatencyConfig:
    feed_us: float = 20.0        # exchange -> strategy market data
    order_us: float = 30.0       # strategy -> exchange order entry
    heartbeat_ms: float = 100.0  # periodic re-quote even if the book is quiet


class Snapshot:
    __slots__ = ("t", "bid", "bq", "ask", "aq", "bids", "asks", "trades", "position", "news")

    def __init__(self, t, bid, bq, ask, aq, bids, asks, trades, position, news=()):
        self.t, self.bid, self.bq, self.ask, self.aq = t, bid, bq, ask, aq
        self.bids, self.asks, self.trades, self.position = bids, asks, trades, position
        self.news = news


class MarketSimulator:
    def __init__(self, cfg: MarketConfig | None = None, strategy=None,
                 latency: LatencyConfig | None = None, record_itch: bool = False,
                 collect_prints: bool = False):
        from .account import Account

        self.cfg = cfg or MarketConfig()
        self.lat = latency or LatencyConfig()
        self.strategy = strategy
        self.rng = random.Random(self.cfg.seed)
        # fair value lives on its own RNG and a fixed 10 ms grid, so every strategy
        # variant run on the same seed faces the *identical* latent price path
        # (common random numbers -> low-variance A/B comparisons)
        self.rng_fv = random.Random(self.cfg.seed * 7919 + 1)
        self.fv_step_ns = 10_000_000
        self.fv_idx = OPEN_NS // self.fv_step_ns
        self.rng_jump = random.Random(self.cfg.seed * 104_729 + 3)
        self.next_jump_t = self._draw_jump_time(OPEN_NS)
        self.book = OrderBook(self.cfg.symbol, self.cfg.tick)
        self.t = OPEN_NS
        self.fv = self.cfg.start_price * 10_000 / self.cfg.tick  # in ticks
        self.next_oid = 1
        self.bg_ids: list[int] = []
        self.bg_pos: dict[int, int] = {}
        self.pending: list = []
        self.seq = 0
        self.account = Account(self.cfg.lot, self.cfg.tick)
        self.mm_orders = {BUY: None, SELL: None}
        self.md_trades: list = []
        self.md_news: list = []
        self.collect_prints = collect_prints
        self.prints: list = []        # (t, aggressor, price, qty, mm_maker)
        self.jumps: deque = deque(maxlen=200)
        self.engine_lat_ns: deque = deque(maxlen=20_000)
        self.events = 0
        self.locate = 1
        self.sym = pad_symbol(self.cfg.symbol)
        self.writer = ItchWriter() if record_itch else None
        if self.writer:
            self.writer.system_event(self.t - 1000, START_OF_MESSAGES)
            self.writer.stock_directory(self.t - 900, self.locate, self.cfg.symbol, self.cfg.lot)
            self.writer.system_event(self.t - 800, START_OF_MARKET)
        self._seed_book()
        if strategy is not None:
            self._schedule(self.t, "hb", None)

    # ================================================================ utils
    def _oid(self) -> int:
        o = self.next_oid
        self.next_oid += 1
        return o

    def _schedule(self, t: int, kind: str, payload) -> None:
        self.seq += 1
        heapq.heappush(self.pending, (t, self.seq, kind, payload))

    def _geom(self, p: float) -> int:
        return int(math.log(1.0 - self.rng.random()) / math.log(1.0 - p))

    def _reg_add(self, oid: int) -> None:
        self.bg_pos[oid] = len(self.bg_ids)
        self.bg_ids.append(oid)

    def _reg_remove(self, oid: int) -> None:
        i = self.bg_pos.pop(oid, None)
        if i is None:
            return
        last = self.bg_ids.pop()
        if last != oid:
            self.bg_ids[i] = last
            self.bg_pos[last] = i

    def mid(self) -> float | None:
        return self.book.mid()

    # ========================================================== order entry
    def _handle_fills(self, fills, aggressor: int, mid_before) -> None:
        w = self.writer
        worst = None
        total = 0
        for f in fills:
            if w:
                w.executed(self.t, self.locate, f.maker_oid, f.qty, f.match_id)
            if f.maker_owner == MM:
                self.account.on_fill(self.t, f.maker_side, f.price, f.qty, mid_before)
                if f.maker_remaining == 0:
                    self.mm_orders[f.maker_side] = None
            elif f.maker_remaining == 0:
                self._reg_remove(f.maker_oid)
            if self.collect_prints:
                self.prints.append((self.t, aggressor, f.price, f.qty, f.maker_owner == MM))
            worst = f.price
            total += f.qty
        if total:
            self.md_trades.append((self.t, aggressor, worst, total, mid_before))

    def _on_news(self, t: int, j: float) -> None:
        """A fair-value jump is *public news* (think: the index future just moved).
        Snipers race to hit quotes that are now stale; the market maker races to
        cancel them. Whoever is faster wins (Budish, Cramton & Shim 2015)."""
        self.jumps.append((t, j))
        cfg = self.cfg
        mid = self.book.mid()
        if mid is None:
            return
        ref = mid / cfg.tick + j
        side = BUY if j > 0 else SELL
        for _ in range(cfg.n_snipers):
            delay = int((50 + self.rng.expovariate(1.0 / max(1.0, cfg.sniper_latency_us - 50))) * 1000)
            qty = cfg.lot * 50          # take *everything* priced on the wrong side of the news
            self._schedule(t + delay, "snipe", (side, ref, qty))
        self.md_news.append((t, j))
        if self.strategy is not None:
            self._schedule(t + int(self.lat.feed_us * 1000), "md", self._snapshot())

    def _limit(self, side: int, price: int, qty: int, ioc: bool = False) -> None:
        mid_before = self.book.mid()
        oid = self._oid()
        fills, rest = self.book.submit_limit(oid, side, price, qty, 0, self.t)
        if fills:
            self._handle_fills(fills, side, mid_before)
        if rest is not None:
            if ioc:
                self.book.delete(oid)          # never displayed: no ITCH message
            else:
                self._reg_add(oid)
                if self.writer:
                    self.writer.add(self.t, self.locate, oid, side, rest.qty, self.sym, price)

    def _market(self, side: int, qty: int) -> None:
        mid_before = self.book.mid()
        fills = self.book.submit_market(side, qty)
        if fills:
            self._handle_fills(fills, side, mid_before)

    def _cancel_random(self) -> None:
        if not self.bg_ids:
            return
        oid = self.bg_ids[int(self.rng.random() * len(self.bg_ids))]
        o = self.book.orders[oid]
        if o.qty > self.cfg.lot and self.rng.random() < 0.15:
            q = (o.qty // (2 * self.cfg.lot)) * self.cfg.lot or self.cfg.lot
            self.book.cancel(oid, q)
            if self.writer:
                self.writer.cancel(self.t, self.locate, oid, q)
        else:
            self.book.delete(oid)
            self._reg_remove(oid)
            if self.writer:
                self.writer.delete(self.t, self.locate, oid)

    # ======================================================= agent behaviour
    def _lp_order(self) -> None:
        cfg, rng = self.cfg, self.rng
        side = BUY if rng.random() < 0.5 else SELL
        k = -1 if rng.random() < cfg.aggressive_prob else self._geom(cfg.depth_p)
        mid = self.book.mid()
        ref = self.fv if mid is None else mid / cfg.tick + cfg.lp_info * (self.fv - mid / cfg.tick)
        if side == BUY:
            px = (math.floor(ref) - k) * cfg.tick
        else:
            px = (math.ceil(ref) + k) * cfg.tick
        qty = cfg.lot * min(20, 1 + self._geom(0.45))
        self._limit(side, px, qty)

    def _noise_taker(self) -> None:
        side = BUY if self.rng.random() < 0.5 else SELL
        self._market(side, self.cfg.lot * min(10, 1 + self._geom(0.55)))

    def _informed(self) -> None:
        mid = self.book.mid()
        if mid is None:
            return
        value = self.fv
        if self.next_jump_t - self.t < self.cfg.leak_window_s * 1e9:
            value += self.next_jump_size      # leaked news: trade ahead of it
        gap = value - mid / self.cfg.tick
        edge = abs(gap) - 0.5
        if edge <= 0 or self.rng.random() > min(1.0, edge / 1.5):
            return
        side = BUY if gap > 0 else SELL
        # sweep everything priced better than fair value (IOC limit at fair value)
        px = (math.floor(value) if side == BUY else math.ceil(value)) * self.cfg.tick
        qty = self.cfg.lot * min(15, 1 + self._geom(0.35) + int(edge))
        self._limit(side, px, qty, ioc=True)

    def _seed_book(self) -> None:
        cfg = self.cfg
        for k in range(12):
            for _ in range(3):
                for side in (BUY, SELL):
                    px = (math.floor(self.fv) - k if side == BUY else math.floor(self.fv) + 1 + k) * cfg.tick
                    self._limit(side, px, cfg.lot * (1 + self._geom(0.45)))

    def shock(self, ticks: float) -> None:
        """Inject a public news shock into fair value."""
        self.fv += ticks
        self._on_news(self.t, ticks)

    # ===================================================== strategy plumbing
    def _snapshot(self) -> Snapshot:
        b = self.book
        bp, bq, ap, aq = b.bbo()
        bids, asks = b.depth(5)
        trades, self.md_trades = self.md_trades, []
        news, self.md_news = self.md_news, []
        return Snapshot(self.t, bp, bq, ap, aq, bids, asks, trades, self.account.position, news)

    def _mm_apply(self, side: int, px, qty: int) -> None:
        book, w, tick = self.book, self.writer, self.cfg.tick
        cur_oid = self.mm_orders[side]
        cur = book.orders.get(cur_oid) if cur_oid is not None else None
        if cur is None:
            self.mm_orders[side] = None
        if px is None or qty <= 0:
            if cur is not None:
                book.delete(cur_oid)
                if w:
                    w.delete(self.t, self.locate, cur_oid)
                self.mm_orders[side] = None
            return
        # post-only: never take liquidity; slide behind the opposite touch
        if side == BUY:
            ba = book.best_ask()
            if ba is not None and px >= ba:
                px = ba - tick
        else:
            bb = book.best_bid()
            if bb is not None and px <= bb:
                px = bb + tick
        if cur is not None:
            if cur.price == px and cur.qty * 2 >= qty:
                if cur.qty > qty:   # size down keeps queue priority (ITCH 'X')
                    book.cancel(cur_oid, cur.qty - qty)
                    if w:
                        w.cancel(self.t, self.locate, cur_oid, cur.qty - qty)
                return
            new = self._oid()
            book.replace(cur_oid, new, px, qty, self.t)
            if w:
                w.replace(self.t, self.locate, cur_oid, new, qty, px)
            self.mm_orders[side] = new
        else:
            new = self._oid()
            book.add(new, side, px, qty, MM, self.t)
            if w:
                w.add(self.t, self.locate, new, side, qty, self.sym, px)
            self.mm_orders[side] = new
        self.account.quotes_sent += 1

    def _handle_pending(self, kind: str, payload) -> None:
        if kind == "snipe":
            side, ref, qty = payload
            before = self.book.bbo()
            tick = self.cfg.tick
            px = (math.floor(ref) if side == BUY else math.ceil(ref)) * tick
            self._limit(side, px, qty, ioc=True)
            if self.strategy is not None and (self.md_trades or self.book.bbo() != before):
                self._schedule(self.t + int(self.lat.feed_us * 1000), "md", self._snapshot())
            return
        if kind == "md":                      # market data reaches the strategy
            q = self.strategy.on_market(payload)
            if q is not None:
                self._schedule(self.t + int(self.lat.order_us * 1000), "ord", q)
        elif kind == "ord":                   # strategy's orders reach the exchange
            bid_px, bid_qty, ask_px, ask_qty = payload
            self._mm_apply(BUY, bid_px, bid_qty)
            self._mm_apply(SELL, ask_px, ask_qty)
        elif kind == "hb":
            self._schedule(self.t + int(self.lat.feed_us * 1000), "md", self._snapshot())
            self._schedule(self.t + int(self.lat.heartbeat_ms * 1e6), "hb", None)

    # ============================================================ main loop
    def _draw_jump_time(self, t: int) -> int:
        r = self.rng_jump
        rate = self.cfg.jump_rate
        self.next_jump_size = r.expovariate(1.0 / self.cfg.jump_ticks) * (1 if r.random() < 0.5 else -1)
        return t + int(r.expovariate(rate) * 1e9) if rate > 0 else 1 << 62

    def _advance(self, t: int) -> None:
        """Diffuse fair value on a fixed 10 ms grid up to time t."""
        idx = t // self.fv_step_ns
        if idx > self.fv_idx:
            vol = self.cfg.sigma * math.sqrt(self.fv_step_ns / 1e9)
            g = self.rng_fv.gauss
            while self.fv_idx < idx:
                self.fv_idx += 1
                self.fv += vol * g(0.0, 1.0)
        self.t = t

    def _jump(self) -> None:
        j = self.next_jump_size
        self.fv += j
        self._on_news(self.t, j)
        self.next_jump_t = self._draw_jump_time(self.t)

    def run_until(self, t_end: int) -> None:
        cfg, rng, book = self.cfg, self.rng, self.book
        pending = self.pending
        lat = self.engine_lat_ns
        clock = time.perf_counter_ns
        strat = self.strategy is not None
        acct = self.account
        while True:
            r_lim = cfg.limit_rate
            r_mkt = cfg.market_rate
            r_inf = cfg.informed_rate * cfg.toxicity
            r_can = cfg.cancel_hazard * len(self.bg_ids)
            rate = r_lim + r_mkt + r_inf + r_can
            t_next = self.t + 1 + int(rng.expovariate(rate) * 1e9)
            tj = self.next_jump_t
            if tj <= t_next and tj <= t_end and not (pending and pending[0][0] < tj):
                self._advance(max(tj, self.t))
                self._jump()
                continue
            if pending and pending[0][0] <= min(t_next, t_end):
                tp, _, kind, payload = heapq.heappop(pending)
                self._advance(max(tp, self.t))
                self._handle_pending(kind, payload)
                continue
            if t_next > t_end:
                self._advance(t_end)
                acct.mark(self.t, book.mid())
                return
            self._advance(t_next)
            before = book.bbo()
            t0 = clock()
            u = rng.random() * rate
            if u < r_lim:
                self._lp_order()
            elif u < r_lim + r_mkt:
                self._noise_taker()
            elif u < r_lim + r_mkt + r_inf:
                self._informed()
            else:
                self._cancel_random()
            # keep both sides alive (a real venue always has *someone* quoting)
            if not book.bid_prices:
                self._limit(BUY, (math.floor(self.fv) - 1) * cfg.tick, cfg.lot * 5)
            if not book.ask_prices:
                self._limit(SELL, (math.ceil(self.fv) + 1) * cfg.tick, cfg.lot * 5)
            lat.append(clock() - t0)
            self.events += 1
            acct.mark(self.t, book.mid())
            if strat and (self.md_trades or book.bbo() != before):
                self._schedule(self.t + int(self.lat.feed_us * 1000), "md", self._snapshot())

    def run_for(self, seconds: float) -> None:
        self.run_until(self.t + int(seconds * 1e9))

    def close(self, path: str | None = None) -> str | None:
        if self.writer:
            self.writer.system_event(self.t + 1, END_OF_MARKET)
            self.writer.system_event(self.t + 2, END_OF_MESSAGES)
            if path:
                return self.writer.save(path)
        return None
