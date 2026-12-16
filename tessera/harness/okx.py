"""
OKX public market data, shaped exactly like the Bybit functions in `data.py`.

Selected with TESSERA_VENUE=okx. Used by the hosted web demo, because Bybit blocks US servers (where
Hugging Face Spaces run) while OKX's public API answers there. Tessera's internal names stay Bybit-style
("BTCUSDT"); this module maps them to OKX perpetual swaps ("BTC-USDT-SWAP").

Units are converted to match Bybit: sizes in the base asset (OKX quotes contracts), volume in base,
turnover in USDT. Only public endpoints, no key: nothing here can place an order.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request

import numpy as np

# www.okx.com is the main host; app.okx.com serves the same API where the main host is blocked.
HOSTS = [h for h in os.environ.get("TESSERA_OKX_HOSTS", "https://www.okx.com,https://app.okx.com").split(",") if h]
UA = "tessera-harness/0.7"
BAR = {"1": "1m", "5": "5m", "15": "15m", "60": "1H", "240": "4H", "D": "1Dutc"}
NAME = "OKX"


class OkxError(RuntimeError):
    pass


_host = {"i": 0}


def _get(path: str, params: dict | None = None, retries: int = 3):
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    last = None
    for k in range(retries * len(HOSTS)):
        base = HOSTS[(_host["i"] + k) % len(HOSTS)]
        try:
            req = urllib.request.Request(f"{base}/api/v5{path}{q}", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.loads(r.read())
            if str(d.get("code")) != "0":
                raise OkxError(f"{path}: {d.get('msg')}")
            _host["i"] = HOSTS.index(base)              # stick with the host that answered
            return d["data"]
        except OkxError as e:                           # an API error is not fixed by another host
            last = e
            time.sleep(0.4 * (k + 1))
            if "Too Many" not in str(e) and k >= retries - 1:
                break
        except (OSError, ValueError) as e:              # network / decode: try the next host
            last = e
            time.sleep(0.2)
    raise OkxError(f"request failed: {path}{q}: {last}")


def inst(symbol: str) -> str:
    """BTCUSDT -> BTC-USDT-SWAP"""
    return symbol[:-4] + "-USDT-SWAP" if symbol.endswith("USDT") else symbol


def sym(inst_id: str) -> str:
    """BTC-USDT-SWAP -> BTCUSDT"""
    return inst_id.replace("-USDT-SWAP", "USDT")


_specs = {"t": 0.0, "d": {}}


def specs() -> dict:
    """instId -> {ctVal, tick, lot, min}; cached for an hour."""
    if time.time() - _specs["t"] > 3600 or not _specs["d"]:
        rows = _get("/public/instruments", {"instType": "SWAP"})
        _specs["d"] = {r["instId"]: {"ct": float(r["ctVal"] or 1), "tick": float(r["tickSz"]), "lot": float(r["lotSz"]),
                                     "min": float(r["minSz"])} for r in rows if r.get("settleCcy") == "USDT"}
        _specs["t"] = time.time()
    return _specs["d"]


def _ct(symbol: str) -> float:
    try:
        return specs().get(inst(symbol), {}).get("ct", 1.0)
    except OkxError:
        return 1.0


def instruments_info(symbols) -> dict:
    out = {}
    for i, s in specs().items():
        k = sym(i)
        if symbols is None or k in symbols:
            out[k] = {"tick": s["tick"], "step": s["lot"] * s["ct"], "min_qty": s["min"] * s["ct"]}
    return out


def klines(symbol: str, interval: str = "5", limit: int = 1000, end_ms: int | None = None) -> np.ndarray:
    """Bars ascending as [ts, o, h, l, c, volume(base), turnover(USDT)], like Bybit (latest bar may be open)."""
    bar = BAR[interval]
    out, after = [], (end_ms + 1 if end_ms else None)
    while len(out) < limit:
        p = {"instId": inst(symbol), "bar": bar, "limit": min(100, limit - len(out))}
        if after:
            p["after"] = after
        rows = _get("/market/history-candles" if after else "/market/candles", p)
        if not rows:
            break
        out += rows
        after = int(rows[-1][0])
        if len(rows) < p["limit"]:
            break
        time.sleep(0.06)                                # history-candles: 20 requests / 2 s
    if not out:
        return np.zeros((0, 7))
    a = np.array([[float(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[6]), float(r[7])]
                  for r in out])
    a = a[np.argsort(a[:, 0], kind="stable")]
    _, idx = np.unique(a[:, 0], return_index=True)
    return a[idx][-limit:]


_aux = {"t": 0.0, "funding": {}, "oi": {}, "mark": {}}


def _aux_refresh() -> None:
    if time.time() - _aux["t"] < 30:
        return
    try:
        _aux["funding"] = {r["instId"]: float(r["fundingRate"] or 0) for r in _get("/public/funding-rate", {"instId": "ANY"})}
    except OkxError:
        pass
    try:
        _aux["oi"] = {r["instId"]: float(r.get("oiUsd") or 0) for r in _get("/public/open-interest", {"instType": "SWAP"})}
        _aux["mark"] = {r["instId"]: float(r["markPx"] or 0) for r in _get("/public/mark-price", {"instType": "SWAP"})}
    except OkxError:
        pass
    _aux["t"] = time.time()


def tickers(symbols=None) -> dict:
    rows = _get("/market/tickers", {"instType": "SWAP"})
    _aux_refresh()
    sp = specs()
    out = {}
    for r in rows:
        i = r["instId"]
        if not i.endswith("-USDT-SWAP"):
            continue
        s = sym(i)
        if symbols is not None and s not in symbols:
            continue
        f = lambda k: float(r.get(k) or 0)  # noqa: E731
        last, op = f("last"), f("open24h")
        ct = sp.get(i, {}).get("ct", 1.0)
        out[s] = {
            "symbol": s, "last": last, "bid": f("bidPx"), "ask": f("askPx"),
            "chg24": (last / op - 1) if op else 0.0, "high24": f("high24h"), "low24": f("low24h"),
            "turnover24": f("volCcy24h") * last, "volume24": f("volCcy24h"), "funding": _aux["funding"].get(i, 0.0),
            "oi_value": _aux["oi"].get(i, 0.0), "mark": _aux["mark"].get(i, last), "prev1h": 0.0,
            "bid_size_usd": f("bidSz") * ct * f("bidPx"), "ask_size_usd": f("askSz") * ct * f("askPx"),
        }
    return out


def orderbook(symbol: str, limit: int = 50) -> dict:
    r = _get("/market/books", {"instId": inst(symbol), "sz": min(400, limit)})[0]
    ct = _ct(symbol)
    return {"bids": [[float(x[0]), float(x[1]) * ct] for x in r["bids"]],
            "asks": [[float(x[0]), float(x[1]) * ct] for x in r["asks"]], "ts": r["ts"]}


def recent_trades(symbol: str, limit: int = 60) -> list:
    ct = _ct(symbol)
    rows = _get("/market/trades", {"instId": inst(symbol), "limit": min(500, limit)})
    return [{"ts": int(x["ts"]), "price": float(x["px"]), "qty": float(x["sz"]) * ct,
             "side": 1 if x["side"] == "buy" else -1} for x in rows]


def funding_page(symbol: str, end: int | None) -> list:
    """One page of settled funding [(ts, rate)], newest first; end = only older than this."""
    p = {"instId": inst(symbol), "limit": 100}
    if end:
        p["after"] = end
    rows = _get("/public/funding-rate-history", p)
    return [(float(x["fundingTime"]), float(x.get("realizedRate") or x["fundingRate"])) for x in rows]


def ratio_history(symbol: str, period: str = "1h", limit: int = 200) -> list:
    """Long/short account ratio across the coin's contracts, as the share of accounts long."""
    rows = _get("/rubik/stat/contracts/long-short-account-ratio", {"ccy": symbol[:-4], "period": period.upper()})
    out = [{"t": int(t), "buy": float(r) / (1 + float(r))} for t, r in rows[:limit]]
    return out[::-1]


def oi_history(symbol: str, interval: str = "1h", limit: int = 200) -> list:
    """Open interest across the coin's contracts (USD), ascending."""
    rows = _get("/rubik/stat/contracts/open-interest-volume", {"ccy": symbol[:-4], "period": interval.upper()})
    return [{"t": int(r[0]), "oi": float(r[1])} for r in rows[:limit]][::-1]


def universe_scan(limit: int = 100) -> list:
    rows = []
    for s, t in tickers().items():
        bid, ask = t["bid"], t["ask"]
        rows.append({"symbol": s, "turnover24": t["turnover24"], "last": t["last"],
                     "spread_bps": (ask - bid) / ((ask + bid) / 2) * 1e4 if bid > 0 and ask > 0 else None,
                     "bid_size_usd": t["bid_size_usd"], "ask_size_usd": t["ask_size_usd"],
                     "funding": t["funding"], "oi_value": t["oi_value"]})
    rows.sort(key=lambda r: -r["turnover24"])
    return rows[:limit]
