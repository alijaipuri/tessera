"""
Bybit public market data (no API key, read-only) + an on-disk kline cache.

TESSERA_VENUE=okx swaps in OKX's public data with the same shapes (see okx.py): Bybit blocks US servers.

Only public endpoints are used. The harness never sends an order to any venue:
execution is simulated by the paper broker in `broker.py`.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request

import numpy as np

BASE = "https://api.bybit.com"
VENUE = os.environ.get("TESSERA_VENUE", "bybit").lower()
NAME = "Bybit"
UA = "tessera-harness/0.2"
BAR_MS = {"1": 60_000, "5": 300_000, "15": 900_000, "60": 3_600_000, "240": 14_400_000, "D": 86_400_000}

UNIVERSE = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT", "HYPEUSDT", "LINKUSDT",
    "XAUUSDT", "NVDAUSDT", "TSLAUSDT", "AAPLUSDT",
]
ASSET_CLASS = {"XAUUSDT": "metal", "NVDAUSDT": "stock", "TSLAUSDT": "stock", "AAPLUSDT": "stock"}


UNIVERSE_FILE = "data/harness/universe.json"


def load_universe() -> list:
    try:
        with open(UNIVERSE_FILE) as f:
            u = json.load(f)
        return u if u else list(UNIVERSE)
    except (OSError, ValueError):
        return list(UNIVERSE)


def save_universe(symbols: list) -> None:
    os.makedirs(os.path.dirname(UNIVERSE_FILE), exist_ok=True)
    with open(UNIVERSE_FILE, "w") as f:
        json.dump(list(symbols), f)


class BybitError(RuntimeError):
    pass


def _get(path: str, params: dict, retries: int = 3) -> dict:
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    last = None
    for k in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.loads(r.read())
            if d.get("retCode") != 0:
                raise BybitError(f"{path}: {d.get('retMsg')}")
            return d["result"]
        except (OSError, ValueError, BybitError) as e:  # network / decode / API error
            last = e
            time.sleep(0.5 * (k + 1))
    raise BybitError(f"request failed: {url}: {last}")


def klines(symbol: str, interval: str = "5", limit: int = 1000, end_ms: int | None = None) -> np.ndarray:
    """Return closed+open bars ascending as float array [ts, o, h, l, c, vol, turnover]."""
    p = {"category": "linear", "symbol": symbol, "interval": interval, "limit": limit}
    if end_ms:
        p["end"] = end_ms
    rows = _get("/v5/market/kline", p)["list"]
    if not rows:
        return np.zeros((0, 7))
    return np.array(rows, dtype=float)[::-1]


def history(symbol: str, days: float, interval: str = "5", cache_dir: str = "data/klines") -> np.ndarray:
    """Closed bars for the last `days`, cached on disk and topped up incrementally."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{symbol}_{interval}.npy")
    bar = BAR_MS[interval]
    now = int(time.time() * 1000)
    start = now - int(days * 86_400_000)
    have = np.load(path) if os.path.exists(path) else np.zeros((0, 7))
    chunks = [have]
    # backfill older history if the cache does not reach far enough back
    if not len(have) or have[0, 0] > start:
        end = int(have[0, 0]) - 1 if len(have) else now
        while end > start:
            k = klines(symbol, interval, 1000, end)
            if not len(k):
                break
            chunks.insert(0, k)
            end = int(k[0, 0]) - 1
            time.sleep(0.05)
    # top up recent bars
    last = int(have[-1, 0]) if len(have) else 0
    if last and now - last > bar:
        end = now
        while True:
            k = klines(symbol, interval, 1000, end)
            if not len(k):
                break
            chunks.append(k)
            if k[0, 0] <= last:
                break
            end = int(k[0, 0]) - 1
            time.sleep(0.05)
    a = np.concatenate([c for c in chunks if len(c)])
    a = a[np.argsort(a[:, 0], kind="stable")]
    _, idx = np.unique(a[:, 0], return_index=True)   # dedupe, keep first
    a = a[idx]
    a = a[a[:, 0] + bar <= now]                          # closed bars only
    a = a[a[:, 0] >= start - bar]
    np.save(path, a)
    return a


def tickers(symbols=None) -> dict:
    rows = _get("/v5/market/tickers", {"category": "linear"})["list"]
    out = {}
    for r in rows:
        s = r["symbol"]
        if symbols is not None and s not in symbols:
            continue
        f = lambda k: float(r.get(k) or 0)  # noqa: E731
        out[s] = {
            "symbol": s, "last": f("lastPrice"), "bid": f("bid1Price"), "ask": f("ask1Price"),
            "chg24": f("price24hPcnt"), "high24": f("highPrice24h"), "low24": f("lowPrice24h"),
            "turnover24": f("turnover24h"), "volume24": f("volume24h"), "funding": f("fundingRate"),
            "oi_value": f("openInterestValue"), "mark": f("markPrice"), "prev1h": f("prevPrice1h"),
        }
    return out


def orderbook(symbol: str, limit: int = 50) -> dict:
    r = _get("/v5/market/orderbook", {"category": "linear", "symbol": symbol, "limit": limit})
    return {"bids": [[float(p), float(q)] for p, q in r["b"]], "asks": [[float(p), float(q)] for p, q in r["a"]],
            "ts": r["ts"]}


def recent_trades(symbol: str, limit: int = 60) -> list:
    r = _get("/v5/market/recent-trade", {"category": "linear", "symbol": symbol, "limit": limit})["list"]
    return [{"ts": int(x["time"]), "price": float(x["price"]), "qty": float(x["size"]),
             "side": 1 if x["side"] == "Buy" else -1} for x in r]


def align(panel: dict) -> tuple[np.ndarray, dict]:
    """Inner-join all symbols on a common timestamp grid."""
    common = None
    for a in panel.values():
        ts = a[:, 0].astype(np.int64)
        common = ts if common is None else np.intersect1d(common, ts)
    out = {}
    for s, a in panel.items():
        idx = np.searchsorted(a[:, 0].astype(np.int64), common)
        out[s] = a[idx]
    return common, out


FUNDING_PAGE = 200


def funding_page(symbol: str, end: int | None) -> list:
    """One page of settled funding [(ts, rate)]; end = only at or before this time."""
    p = {"category": "linear", "symbol": symbol, "limit": FUNDING_PAGE}
    if end:
        p["endTime"] = end
    lst = _get("/v5/market/funding/history", p)["list"]
    return [(float(x["fundingRateTimestamp"]), float(x["fundingRate"])) for x in lst]


def instruments_info(symbols) -> dict:
    """symbol -> {tick, step, min_qty}: price tick, quantity step and minimum quantity (base units)."""
    rows = _get("/v5/market/instruments-info", {"category": "linear", "limit": 1000})["list"]
    return {r["symbol"]: {"tick": float(r["priceFilter"]["tickSize"]), "step": float(r["lotSizeFilter"]["qtyStep"]),
                          "min_qty": float(r["lotSizeFilter"]["minOrderQty"])}
            for r in rows if symbols is None or r["symbol"] in symbols}


def funding_history(symbol: str, start_ms: int, cache_dir: str = "data/funding") -> np.ndarray:
    """Settled funding rates [ts, rate] ascending since start_ms (cached, topped up)."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{symbol}.npy")
    have = np.load(path) if os.path.exists(path) else np.zeros((0, 2))
    rows = []
    end = None
    while True:
        try:
            chunk = funding_page(symbol, end)
        except RuntimeError:
            break
        if not chunk:
            break
        rows += chunk
        oldest = min(c[0] for c in chunk)
        if oldest <= start_ms or (len(have) and oldest <= have[-1, 0]) or len(chunk) < FUNDING_PAGE:
            break
        end = int(oldest) - 1
    new = np.array(sorted(set(rows)), dtype=float) if rows else np.zeros((0, 2))
    allr = np.vstack([have, new]) if len(have) else new
    if len(allr):
        _, idx = np.unique(allr[:, 0], return_index=True)
        allr = allr[idx]
        np.save(path, allr)
    return allr[allr[:, 0] >= start_ms - 86_400_000] if len(allr) else allr


def ratio_history(symbol: str, period: str = "1h", limit: int = 200) -> list:
    """Bybit long/short account ratio (share of accounts long)."""
    lst = _get("/v5/market/account-ratio", {"category": "linear", "symbol": symbol, "period": period, "limit": limit})["list"]
    return [{"t": int(x["timestamp"]), "buy": float(x["buyRatio"])} for x in lst][::-1]


def oi_history(symbol: str, interval: str = "1h", limit: int = 200) -> list:
    lst = _get("/v5/market/open-interest", {"category": "linear", "symbol": symbol, "intervalTime": interval,
                                             "limit": limit})["list"]
    return [{"t": int(x["timestamp"]), "oi": float(x["openInterest"])} for x in lst][::-1]


def universe_scan(limit: int = 100) -> list:
    """Top USDT perps by 24h turnover with spread and listing flags (for the UNIV picker)."""
    tk = _get("/v5/market/tickers", {"category": "linear"})["list"]
    rows = []
    for t in tk:
        s = t["symbol"]
        if not s.endswith("USDT"):
            continue
        try:
            bid, ask, last = float(t["bid1Price"]), float(t["ask1Price"]), float(t["lastPrice"])
            rows.append({"symbol": s, "turnover24": float(t["turnover24h"]), "last": last,
                         "spread_bps": (ask - bid) / ((ask + bid) / 2) * 1e4 if bid > 0 and ask > 0 else None,
                         "bid_size_usd": float(t.get("bid1Size") or 0) * bid, "ask_size_usd": float(t.get("ask1Size") or 0) * ask,
                         "funding": float(t.get("fundingRate") or 0), "oi_value": float(t.get("openInterestValue") or 0)})
        except (KeyError, ValueError):
            continue
    rows.sort(key=lambda r: -r["turnover24"])
    return rows[:limit]


if VENUE == "okx":                                   # same function names and shapes, OKX underneath
    from . import okx as _okx
    NAME = _okx.NAME
    FUNDING_PAGE = 100
    klines, tickers, orderbook, recent_trades = _okx.klines, _okx.tickers, _okx.orderbook, _okx.recent_trades
    funding_page, instruments_info = _okx.funding_page, _okx.instruments_info
    ratio_history, oi_history, universe_scan = _okx.ratio_history, _okx.oi_history, _okx.universe_scan
