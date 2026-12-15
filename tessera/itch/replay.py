"""
ITCH 5.0 feed handler: decodes a message stream and reconstructs a full L3
order book per instrument. Works on both Tessera-generated files and real
NASDAQ sample files (https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/).
"""
from __future__ import annotations

import time
from array import array
from collections import Counter

from ..book import BUY, SELL, OrderBook
from .protocol import MSG, iter_raw

_A, _F, _E, _C, _X, _D, _U, _P, _S, _R = 65, 70, 69, 67, 88, 68, 85, 80, 83, 82


class ItchReplayer:
    """
    callback(ts_ns, locate, book, msg_type_int, trade) is invoked after each
    book-affecting message; `trade` is (aggressor_side, price, qty) for
    executions and None otherwise.
    """

    def __init__(self, symbols=None, measure_latency: bool = False, callback=None):
        self.books: dict[int, OrderBook] = {}
        self.names: dict[int, str] = {}
        self.wanted = {s.upper() for s in symbols} if symbols else None
        self.measure = measure_latency
        self.callback = callback
        self.counts: Counter = Counter()
        self.latency: dict[str, array] = {}
        self.last_ts = 0
        self.elapsed_s = 0.0
        self.trades = 0
        self.volume = 0

    def book_for(self, symbol: str) -> OrderBook | None:
        for loc, name in self.names.items():
            if name == symbol:
                return self.books.get(loc)
        return None

    def run(self, path: str, max_messages: int | None = None) -> "ItchReplayer":
        uA, uF, uE, uC = MSG[b"A"].unpack_from, MSG[b"F"].unpack_from, MSG[b"E"].unpack_from, MSG[b"C"].unpack_from
        uX, uD, uU, uR = MSG[b"X"].unpack_from, MSG[b"D"].unpack_from, MSG[b"U"].unpack_from, MSG[b"R"].unpack_from
        books, wanted, cb = self.books, self.wanted, self.callback
        counts = self.counts
        measure = self.measure
        lat = self.latency
        clock = time.perf_counter_ns
        n = 0
        t_start = time.perf_counter()

        for p in iter_raw(path):
            if measure:
                t0 = clock()
            mt = p[0]
            locate = (p[1] << 8) | p[2]
            trade = None

            if mt == _R:
                f = uR(p)
                name = f[5].decode("ascii").strip()
                if wanted is None or name in wanted:
                    self.names[locate] = name
                    books[locate] = OrderBook(name)
                counts["R"] += 1
                continue
            if mt == _S:
                counts["S"] += 1
                continue

            book = books.get(locate)
            if book is None:
                if wanted is not None:
                    continue
                book = books[locate] = OrderBook(str(locate))
                self.names[locate] = str(locate)

            if mt == _A or mt == _F:
                f = uA(p) if mt == _A else uF(p)
                book.add(f[5], BUY if f[6] == b"B" else SELL, f[9], f[7])
                key = "A"
            elif mt == _E:
                f = uE(p)
                o = book.execute(f[5], f[6])
                trade = (-o.side, o.price, f[6])
                key = "E"
            elif mt == _X:
                f = uX(p)
                book.cancel(f[5], f[6])
                key = "X"
            elif mt == _D:
                f = uD(p)
                book.delete(f[5])
                key = "D"
            elif mt == _U:
                f = uU(p)
                book.replace(f[5], f[6], f[8], f[7])
                key = "U"
            elif mt == _C:
                f = uC(p)
                o = book.execute(f[5], f[6])
                trade = (-o.side, f[9], f[6])
                key = "C"
            else:
                counts[chr(mt)] += 1
                continue

            ts = (f[3] << 32) | f[4]
            self.last_ts = ts
            if trade is not None:
                self.trades += 1
                self.volume += trade[2]
            if cb is not None:
                cb(ts, locate, book, mt, trade)
            if measure:
                dt = clock() - t0
                a = lat.get(key)
                if a is None:
                    a = lat[key] = array("q")
                a.append(dt)
            counts[key] += 1
            n += 1
            if max_messages and n >= max_messages:
                break

        self.elapsed_s = time.perf_counter() - t_start
        return self

    @property
    def total_messages(self) -> int:
        return sum(self.counts.values())
