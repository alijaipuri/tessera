"""
L3 (order-by-order) limit order book with price-time priority matching.

Design notes (the things interviewers ask about):
  * Prices are integers in ITCH units (1/10000 $). Never use floats for prices.
  * Each price level is an intrusive doubly linked list of orders, so a cancel
    anywhere in the queue is O(1) once the order is found via the id hash map.
  * Price levels per side live in a dict (price -> Level) plus a sorted list of
    active prices maintained with `bisect`. Best price is O(1); adding or removing
    a *level* is O(L) memmove in C, which in practice beats a tree because
    L (active levels) is small and the list is cache-friendly.
  * `add/execute/cancel/delete/replace` mirror the ITCH 5.0 message semantics
    (passive book reconstruction). `submit_limit/submit_market` run the matching
    engine used by the exchange simulator.
"""
from __future__ import annotations

from bisect import bisect_left, insort

BUY = 1
SELL = -1


class Order:
    __slots__ = ("oid", "side", "price", "qty", "owner", "ts", "level", "prev", "next")

    def __init__(self, oid: int, side: int, price: int, qty: int, owner: int = 0, ts: int = 0):
        self.oid = oid
        self.side = side
        self.price = price
        self.qty = qty
        self.owner = owner
        self.ts = ts
        self.level: Level | None = None
        self.prev: Order | None = None
        self.next: Order | None = None

    def __repr__(self) -> str:  # pragma: no cover
        s = "B" if self.side == BUY else "S"
        return f"Order({self.oid},{s},{self.price},{self.qty},owner={self.owner})"


class Level:
    __slots__ = ("price", "head", "tail", "qty", "count")

    def __init__(self, price: int):
        self.price = price
        self.head: Order | None = None
        self.tail: Order | None = None
        self.qty = 0
        self.count = 0

    def append(self, o: Order) -> None:
        o.level = self
        o.prev = self.tail
        o.next = None
        if self.tail is None:
            self.head = o
        else:
            self.tail.next = o
        self.tail = o
        self.qty += o.qty
        self.count += 1

    def unlink(self, o: Order) -> None:
        if o.prev is None:
            self.head = o.next
        else:
            o.prev.next = o.next
        if o.next is None:
            self.tail = o.prev
        else:
            o.next.prev = o.prev
        self.qty -= o.qty
        self.count -= 1
        o.level = o.prev = o.next = None


class Fill:
    """One maker execution produced by the matching engine."""
    __slots__ = ("maker_oid", "maker_owner", "maker_side", "price", "qty", "maker_remaining", "match_id")

    def __init__(self, maker_oid, maker_owner, maker_side, price, qty, maker_remaining, match_id):
        self.maker_oid = maker_oid
        self.maker_owner = maker_owner
        self.maker_side = maker_side
        self.price = price
        self.qty = qty
        self.maker_remaining = maker_remaining
        self.match_id = match_id


class OrderBook:
    def __init__(self, symbol: str = "", tick: int = 100):
        self.symbol = symbol
        self.tick = tick
        self.orders: dict[int, Order] = {}
        self.bid_levels: dict[int, Level] = {}
        self.ask_levels: dict[int, Level] = {}
        self.bid_prices: list[int] = []  # ascending; best bid = [-1]
        self.ask_prices: list[int] = []  # ascending; best ask = [0]
        self.match_seq = 0

    # ------------------------------------------------------------------ queries
    def best_bid(self) -> int | None:
        return self.bid_prices[-1] if self.bid_prices else None

    def best_ask(self) -> int | None:
        return self.ask_prices[0] if self.ask_prices else None

    def bbo(self):
        """(bid_px, bid_qty, ask_px, ask_qty); None where a side is empty."""
        bp = self.bid_prices[-1] if self.bid_prices else None
        ap = self.ask_prices[0] if self.ask_prices else None
        bq = self.bid_levels[bp].qty if bp is not None else 0
        aq = self.ask_levels[ap].qty if ap is not None else 0
        return bp, bq, ap, aq

    def mid(self) -> float | None:
        if not self.bid_prices or not self.ask_prices:
            return None
        return (self.bid_prices[-1] + self.ask_prices[0]) / 2.0

    def depth(self, n: int = 10):
        """Top-n levels: ([(price, qty, count)...] bids best-first, asks best-first)."""
        bids = [(p, self.bid_levels[p].qty, self.bid_levels[p].count)
                for p in self.bid_prices[-1:-n - 1:-1]]
        asks = [(p, self.ask_levels[p].qty, self.ask_levels[p].count)
                for p in self.ask_prices[:n]]
        return bids, asks

    def queue_ahead(self, oid: int) -> int:
        """Shares resting ahead of `oid` at its price level (its queue position)."""
        o = self.orders.get(oid)
        if o is None:
            return -1
        ahead = 0
        cur = o.prev
        while cur is not None:
            ahead += cur.qty
            cur = cur.prev
        return ahead

    def is_crossed(self) -> bool:
        return bool(self.bid_prices and self.ask_prices and self.bid_prices[-1] >= self.ask_prices[0])

    def __len__(self) -> int:
        return len(self.orders)

    # ------------------------------------------------------- level management
    def _level(self, side: int, price: int) -> Level:
        if side == BUY:
            lvl = self.bid_levels.get(price)
            if lvl is None:
                lvl = self.bid_levels[price] = Level(price)
                insort(self.bid_prices, price)
        else:
            lvl = self.ask_levels.get(price)
            if lvl is None:
                lvl = self.ask_levels[price] = Level(price)
                insort(self.ask_prices, price)
        return lvl

    def _drop_level_if_empty(self, side: int, lvl: Level) -> None:
        if lvl.count:
            return
        p = lvl.price
        if side == BUY:
            del self.bid_levels[p]
            prices = self.bid_prices
        else:
            del self.ask_levels[p]
            prices = self.ask_prices
        del prices[bisect_left(prices, p)]

    def _unlink(self, o: Order) -> None:
        lvl = o.level
        lvl.unlink(o)
        self._drop_level_if_empty(o.side, lvl)

    # -------------------------------------------- passive (ITCH) operations
    def add(self, oid: int, side: int, price: int, qty: int, owner: int = 0, ts: int = 0) -> Order:
        if oid in self.orders:
            raise KeyError(f"duplicate order id {oid}")
        o = Order(oid, side, price, qty, owner, ts)
        self.orders[oid] = o
        self._level(side, price).append(o)
        return o

    def execute(self, oid: int, qty: int) -> Order:
        """Resting order `oid` traded `qty` shares (ITCH 'E'/'C')."""
        o = self.orders[oid]
        if qty >= o.qty:
            qty = o.qty
            self._unlink(o)
            del self.orders[oid]
            o.qty = 0
        else:
            o.qty -= qty
            o.level.qty -= qty
        return o

    def cancel(self, oid: int, qty: int | None = None) -> int:
        """Partial cancel (ITCH 'X') or full delete when qty is None/≥ remaining ('D').
        Partial cancels keep time priority. Returns shares removed."""
        o = self.orders.get(oid)
        if o is None:
            return 0
        if qty is None or qty >= o.qty:
            removed = o.qty
            self._unlink(o)
            del self.orders[oid]
            return removed
        o.qty -= qty
        o.level.qty -= qty
        return qty

    def delete(self, oid: int) -> int:
        return self.cancel(oid, None)

    def replace(self, oid: int, new_oid: int, price: int, qty: int, ts: int = 0) -> Order:
        """ITCH 'U': cancel + new order with a new id. Loses time priority."""
        o = self.orders[oid]
        side, owner = o.side, o.owner
        self.delete(oid)
        return self.add(new_oid, side, price, qty, owner, ts)

    # ------------------------------------------------------- matching engine
    def submit_limit(self, oid: int, side: int, price: int, qty: int, owner: int = 0, ts: int = 0):
        """Aggressive-or-passive limit order. Matches against the opposite side
        with price-time priority, rests any remainder. Returns (fills, resting_order|None)."""
        fills: list[Fill] = []
        if side == BUY:
            prices, levels = self.ask_prices, self.ask_levels
            while qty and prices and prices[0] <= price:
                qty = self._match_level(levels[prices[0]], SELL, qty, fills)
        else:
            prices, levels = self.bid_prices, self.bid_levels
            while qty and prices and prices[-1] >= price:
                qty = self._match_level(levels[prices[-1]], BUY, qty, fills)
        rest = self.add(oid, side, price, qty, owner, ts) if qty > 0 else None
        return fills, rest

    def submit_market(self, side: int, qty: int):
        """Market order; any unfilled remainder is discarded (IOC)."""
        fills: list[Fill] = []
        if side == BUY:
            prices, levels = self.ask_prices, self.ask_levels
            while qty and prices:
                qty = self._match_level(levels[prices[0]], SELL, qty, fills)
        else:
            prices, levels = self.bid_prices, self.bid_levels
            while qty and prices:
                qty = self._match_level(levels[prices[-1]], BUY, qty, fills)
        return fills

    def _match_level(self, lvl: Level, maker_side: int, qty: int, fills: list) -> int:
        orders = self.orders
        while qty and lvl.head is not None:
            m = lvl.head
            trade = m.qty if m.qty < qty else qty
            qty -= trade
            self.match_seq += 1
            if trade == m.qty:
                lvl.unlink(m)
                del orders[m.oid]
                m.qty = 0
            else:
                m.qty -= trade
                lvl.qty -= trade
            fills.append(Fill(m.oid, m.owner, maker_side, lvl.price, trade, m.qty, self.match_seq))
        if lvl.count == 0:
            self._drop_level_if_empty(maker_side, lvl)
        return qty

    # ------------------------------------------------------------ utilities
    def snapshot(self):
        """Full L2 snapshot (for verification): (bids desc, asks asc) of (price, qty, count)."""
        return self.depth(10 ** 9)
