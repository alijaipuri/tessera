"""
Multi-venue live market hub.

One asyncio loop in a daemon thread holds WebSocket connections to five public
venues and keeps, in memory:

* Bybit linear perps: a full depth-50 L2 book (snapshot + deltas, reset on
  re-snapshot) and the trade tape for the microstructure coins; tickers (funding,
  OI, mark/index) and the liquidation tape for the whole universe.
* Binance USD-M futures, Binance spot, OKX swap, Coinbase spot: best bid/offer
  (+ trades where public) for the same coins, for cross-venue price discovery.

Every message is stamped on arrival. Each venue's clock offset is estimated
NTP-style from its REST time endpoint (offset = server − (send + RTT/2)), so feed
latency = local arrival − exchange event time (corrected). The uncertainty of
that estimate (RTT/2) is reported next to it.

All endpoints are public market data. Nothing here can place an order.
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
import urllib.request
from collections import defaultdict, deque

import numpy as np

COINS = ("BTC", "ETH", "SOL")
VENUES = ("bybit", "binance", "binance_spot", "okx", "coinbase")
VENUE_LABEL = {"bybit": "Bybit perp", "binance": "Binance perp", "binance_spot": "Binance spot",
               "okx": "OKX perp", "coinbase": "Coinbase spot"}
OKX_CT = {"BTC": 0.01, "ETH": 0.1, "SOL": 1.0}          # contract value in coin
UA = "tessera-hub/0.3"


def now_ms() -> float:
    return time.time() * 1000.0


class L2Book:
    """Price-level book from Bybit snapshot/delta messages."""
    __slots__ = ("bids", "asks", "ts", "seq", "updates")

    def __init__(self):
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.ts = 0
        self.seq = 0
        self.updates = 0

    def apply(self, data: dict, snapshot: bool) -> None:
        if snapshot:
            self.bids.clear(); self.asks.clear()
        for side, book in (("b", self.bids), ("a", self.asks)):
            for p, q in data.get(side, ()):
                p, q = float(p), float(q)
                if q == 0.0:
                    book.pop(p, None)
                else:
                    book[p] = q
        self.seq = data.get("seq", self.seq)
        self.updates += 1

    def levels(self, n: int = 50):
        b = sorted(self.bids.items(), key=lambda x: -x[0])[:n]
        a = sorted(self.asks.items(), key=lambda x: x[0])[:n]
        return b, a

    def top(self):
        if not self.bids or not self.asks:
            return None
        bp = max(self.bids); ap = min(self.asks)
        return bp, self.bids[bp], ap, self.asks[ap]


class FeedStats:
    def __init__(self):
        self.msgs = 0
        self.connects = 0
        self.last_msg = 0.0
        self.lat = deque(maxlen=4000)          # corrected one-way latency samples (ms)
        self.raw = deque(maxlen=4000)          # arrival − exchange timestamp, uncorrected
        self.errors = 0
        self.last_error = ""
        self.connected = False
        self.start = time.time()

    def summary(self, offset_unc: float | None) -> dict:
        lat = np.array(self.lat) if self.lat else np.array([np.nan, np.nan])
        el = max(1e-9, time.time() - self.start)
        return {"connected": self.connected, "msgs": self.msgs, "rate": self.msgs / el, "connects": self.connects,
                "last_msg_age_ms": (now_ms() - self.last_msg) if self.last_msg else None,
                "lat_p50": float(np.nanpercentile(lat, 50)), "lat_p90": float(np.nanpercentile(lat, 90)),
                "lat_p99": float(np.nanpercentile(lat, 99)), "lat_n": len(self.lat),
                "raw_p50": float(np.median(self.raw)) if self.raw else None,
                "clock_unc_ms": offset_unc, "errors": self.errors, "last_error": self.last_error}


class Hub:
    def __init__(self, coins=COINS, bybit_universe=()):
        self.coins = tuple(coins)
        self.universe = tuple(bybit_universe) or tuple(c + "USDT" for c in coins)
        self.lock = threading.RLock()
        self.books: dict[str, L2Book] = {c: L2Book() for c in self.coins}          # Bybit L2
        self.bbo: dict[tuple, tuple] = {}            # (venue, coin) -> (bid, bq, ask, aq, exch_ms, recv_ms)
        self.trades: dict[tuple, deque] = defaultdict(lambda: deque(maxlen=20000))  # (venue, coin) -> (exch_ms, recv, px, qty, side)
        self.liqs: deque = deque(maxlen=500)
        self.tickers: dict[str, dict] = {}
        self.stats: dict[str, FeedStats] = {v: FeedStats() for v in VENUES}
        self.clock: dict[str, dict] = {}            # venue -> {offset, unc, t}
        self.listeners: list = []                   # callbacks(kind, venue, coin, payload) on the hub thread
        self._loop = None
        self._thread = None
        self._stop = False

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> "Hub":
        self._thread = threading.Thread(target=self._run, name="tessera-hub", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop = True

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        tasks = [self._bybit(), self._binance(), self._binance_spot(), self._okx(), self._coinbase(), self._clock_sync()]
        self._loop.run_until_complete(asyncio.gather(*tasks))

    def _emit(self, kind, venue, coin, payload) -> None:
        for fn in self.listeners:
            try:
                fn(kind, venue, coin, payload)
            except Exception as e:  # noqa: BLE001 - a listener bug must not kill the feed
                self.stats[venue].errors += 1
                self.stats[venue].last_error = f"listener: {e!r}"[:200]

    def _lat(self, venue: str, exch_ms: float, recv: float) -> None:
        if not exch_ms:
            return
        st = self.stats[venue]
        st.raw.append(recv - exch_ms)
        c = self.clock.get(venue)
        if c is not None:
            st.lat.append(recv - (exch_ms - c["offset"]))

    async def _connect_loop(self, venue: str, url: str, on_open, on_msg, ping=None, ping_every=20.0):
        import websockets
        st = self.stats[venue]
        backoff = 1.0
        while not self._stop:
            try:
                async with websockets.connect(url, open_timeout=10, ping_interval=None, max_size=2 ** 24,
                                              user_agent_header=UA) as ws:
                    st.connected, st.connects = True, st.connects + 1
                    backoff = 1.0
                    await on_open(ws)
                    last_ping = time.time()
                    while not self._stop:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=ping_every)
                        except asyncio.TimeoutError:
                            raw = None
                        if ping is not None and time.time() - last_ping >= ping_every:
                            await ws.send(ping)
                            last_ping = time.time()
                        if raw is None:
                            continue
                        recv = now_ms()
                        st.msgs += 1
                        st.last_msg = recv
                        if raw == "pong":
                            continue
                        try:
                            on_msg(json.loads(raw), recv)
                        except Exception as e:  # noqa: BLE001
                            st.errors += 1
                            st.last_error = f"{type(e).__name__}: {e}"[:200]
            except Exception as e:  # noqa: BLE001 - reconnect on any network failure
                st.last_error = f"{type(e).__name__}: {e}"[:200]
                st.errors += 1
            st.connected = False
            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2)

    # ------------------------------------------------------------------ Bybit
    async def _bybit(self):
        args = [f"orderbook.50.{c}USDT" for c in self.coins] + [f"publicTrade.{c}USDT" for c in self.coins]
        args += [f"tickers.{s}" for s in self.universe] + [f"allLiquidation.{s}" for s in self.universe]

        async def on_open(ws):
            for c in self.coins:
                self.books[c] = L2Book()
            for i in range(0, len(args), 10):
                await ws.send(json.dumps({"op": "subscribe", "args": args[i:i + 10]}))

        def on_msg(m, recv):
            topic = m.get("topic")
            if not topic:
                return
            kind, _, rest = topic.partition(".")
            if kind == "orderbook":
                coin = rest.split(".")[1].replace("USDT", "")
                bk = self.books[coin]
                with self.lock:
                    bk.apply(m["data"], m.get("type") == "snapshot")
                    bk.ts = m.get("cts") or m.get("ts")
                    top = bk.top()
                    if top:
                        self.bbo[("bybit", coin)] = (*top, bk.ts, recv)
                self._lat("bybit", m.get("ts"), recv)
                self._emit("book", "bybit", coin, recv)
            elif kind == "publicTrade":
                coin = rest.replace("USDT", "")
                rows = [(float(d["T"]), recv, float(d["p"]), float(d["v"]), 1 if d["S"] == "Buy" else -1) for d in m["data"]]
                with self.lock:
                    self.trades[("bybit", coin)].extend(rows)
                self._lat("bybit", rows[-1][0], recv)
                self._emit("trades", "bybit", coin, rows)
            elif kind == "tickers":
                d = m["data"]
                with self.lock:
                    t = self.tickers.setdefault(d["symbol"], {})
                    t.update({k: v for k, v in d.items() if v not in (None, "")})
                    t["_recv"] = recv
            elif kind == "allLiquidation":
                with self.lock:
                    for d in m["data"]:
                        # S = side of the liquidated position: Buy → a long was liquidated
                        self.liqs.appendleft({"t": int(d["T"]), "symbol": d["s"], "side": "long" if d["S"] == "Buy" else "short",
                                              "qty": float(d["v"]), "price": float(d["p"]),
                                              "notional": float(d["v"]) * float(d["p"])})
        await self._connect_loop("bybit", "wss://stream.bybit.com/v5/public/linear", on_open, on_msg,
                                 ping=json.dumps({"op": "ping"}), ping_every=18)

    # ------------------------------------------------------------------ Binance
    async def _binance(self):
        async def on_open(ws):
            pass

        def on_msg(m, recv):
            d = m.get("data") or {}
            coin = d.get("s", "").replace("USDT", "")
            if d.get("e") == "bookTicker":
                with self.lock:
                    self.bbo[("binance", coin)] = (float(d["b"]), float(d["B"]), float(d["a"]), float(d["A"]), d["T"], recv)
                self._lat("binance", d["T"], recv)
                self._emit("bbo", "binance", coin, recv)
            elif d.get("e") == "aggTrade":
                row = (float(d["T"]), recv, float(d["p"]), float(d["q"]), -1 if d["m"] else 1)
                with self.lock:
                    self.trades[("binance", coin)].append(row)
                self._lat("binance", d["T"], recv)
        # Binance USD-M splits its streams: book tickers on /public, trades on /market
        book = "/".join(f"{c.lower()}usdt@bookTicker" for c in self.coins)
        trd = "/".join(f"{c.lower()}usdt@aggTrade" for c in self.coins)
        await asyncio.gather(
            self._connect_loop("binance", f"wss://fstream.binance.com/public/stream?streams={book}", on_open, on_msg),
            self._connect_loop("binance", f"wss://fstream.binance.com/market/stream?streams={trd}", on_open, on_msg))

    async def _binance_spot(self):
        streams = "/".join(f"{c.lower()}usdt@bookTicker/{c.lower()}usdt@trade" for c in self.coins)

        async def on_open(ws):
            pass

        def on_msg(m, recv):
            d = m.get("data") or {}
            coin = d.get("s", "").replace("USDT", "")
            if "e" not in d and "b" in d:          # spot bookTicker has no event time
                with self.lock:
                    self.bbo[("binance_spot", coin)] = (float(d["b"]), float(d["B"]), float(d["a"]), float(d["A"]), 0, recv)
                self._emit("bbo", "binance_spot", coin, recv)
            elif d.get("e") == "trade":
                row = (float(d["T"]), recv, float(d["p"]), float(d["q"]), -1 if d["m"] else 1)
                with self.lock:
                    self.trades[("binance_spot", coin)].append(row)
                self._lat("binance_spot", d["T"], recv)
        await self._connect_loop("binance_spot", f"wss://stream.binance.com:9443/stream?streams={streams}", on_open, on_msg)

    # ------------------------------------------------------------------ OKX
    async def _okx(self):
        args = [{"channel": "bbo-tbt", "instId": f"{c}-USDT-SWAP"} for c in self.coins]
        args += [{"channel": "trades", "instId": f"{c}-USDT-SWAP"} for c in self.coins]

        async def on_open(ws):
            await ws.send(json.dumps({"op": "subscribe", "args": args}))

        def on_msg(m, recv):
            arg = m.get("arg") or {}
            if "data" not in m:
                return
            coin = arg.get("instId", "").split("-")[0]
            ct = OKX_CT.get(coin, 1.0)
            if arg.get("channel") == "bbo-tbt":
                d = m["data"][0]
                if not d["bids"] or not d["asks"]:
                    return
                ts = float(d["ts"])
                with self.lock:
                    self.bbo[("okx", coin)] = (float(d["bids"][0][0]), float(d["bids"][0][1]) * ct,
                                               float(d["asks"][0][0]), float(d["asks"][0][1]) * ct, ts, recv)
                self._lat("okx", ts, recv)
                self._emit("bbo", "okx", coin, recv)
            elif arg.get("channel") == "trades":
                rows = [(float(d["ts"]), recv, float(d["px"]), float(d["sz"]) * ct, 1 if d["side"] == "buy" else -1) for d in m["data"]]
                with self.lock:
                    self.trades[("okx", coin)].extend(rows)
                self._lat("okx", rows[-1][0], recv)
        await self._connect_loop("okx", "wss://ws.okx.com:8443/ws/v5/public", on_open, on_msg, ping="ping", ping_every=20)

    # ------------------------------------------------------------------ Coinbase
    async def _coinbase(self):
        async def on_open(ws):
            await ws.send(json.dumps({"type": "subscribe", "product_ids": [f"{c}-USD" for c in self.coins],
                                      "channels": ["ticker"]}))

        def on_msg(m, recv):
            if m.get("type") != "ticker":
                return
            coin = m["product_id"].split("-")[0]
            ts = _iso_ms(m.get("time"))
            with self.lock:
                self.bbo[("coinbase", coin)] = (float(m["best_bid"]), float(m.get("best_bid_size") or 0),
                                                float(m["best_ask"]), float(m.get("best_ask_size") or 0), ts, recv)
                if m.get("last_size"):
                    self.trades[("coinbase", coin)].append((ts, recv, float(m["price"]), float(m["last_size"]),
                                                            1 if m.get("side") == "buy" else -1))
            self._lat("coinbase", ts, recv)
            self._emit("bbo", "coinbase", coin, recv)
        await self._connect_loop("coinbase", "wss://ws-feed.exchange.coinbase.com", on_open, on_msg)

    # ------------------------------------------------------------------ clock sync
    async def _clock_sync(self):
        """NTP-style offset per venue from REST time endpoints; keeps the lowest-RTT sample."""
        eps = {
            "bybit": ("https://api.bybit.com/v5/market/time", lambda d: int(d["result"]["timeNano"]) / 1e6),
            "binance": ("https://fapi.binance.com/fapi/v1/time", lambda d: float(d["serverTime"])),
            "binance_spot": ("https://api.binance.com/api/v3/time", lambda d: float(d["serverTime"])),
            "okx": ("https://www.okx.com/api/v5/public/time", lambda d: float(d["data"][0]["ts"])),
            "coinbase": ("https://api.exchange.coinbase.com/time", lambda d: float(d["epoch"]) * 1000),
        }
        loop = asyncio.get_running_loop()

        async def one(v, url, parse):
            best = None
            for _ in range(5):
                try:
                    t0 = now_ms()
                    d = await loop.run_in_executor(None, _get_json, url)
                    t1 = now_ms()
                    srv = parse(d)
                    rtt = t1 - t0
                    if best is None or rtt < best[1]:
                        best = (srv - (t0 + rtt / 2), rtt)
                except Exception:  # noqa: BLE001 - venue REST may be unreachable; keep the old estimate
                    return
            if best is not None:
                self.clock[v] = {"offset": best[0], "unc": best[1] / 2, "t": now_ms()}

        while not self._stop:
            await asyncio.gather(*(one(v, u, p) for v, (u, p) in eps.items()))
            await asyncio.sleep(300)

    # ------------------------------------------------------------------ snapshots for the API
    def bbo_snapshot(self) -> dict:
        with self.lock:
            return {f"{v}:{c}": {"venue": v, "coin": c, "bid": b[0], "bq": b[1], "ask": b[2], "aq": b[3],
                                 "exch_ms": b[4], "recv_ms": b[5]} for (v, c), b in self.bbo.items()}

    def feed_status(self) -> dict:
        return {v: {"label": VENUE_LABEL[v], **self.stats[v].summary(self.clock.get(v, {}).get("unc")),
                    "clock_offset_ms": self.clock.get(v, {}).get("offset")} for v in VENUES}


def _iso_ms(s: str | None) -> float:
    if not s:
        return 0.0
    from datetime import datetime
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000.0
    except ValueError:
        return 0.0


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.loads(r.read())
