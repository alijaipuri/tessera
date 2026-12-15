"""
Signed Bybit v5 REST client, restricted to demo-funds venues.

SAFETY: signed requests can only go to the hosts in ALLOWED. Bybit Demo Trading
(demo funds on the real mainnet order book) and Bybit Testnet. There is no
real-money host in this file and no setting that adds one.

Keys are read from data/.env (owner-only permissions), never logged, never sent
to the browser (the API returns only the last four characters).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
import time
import urllib.error
import urllib.parse
import urllib.request

ALLOWED = {"demo": "https://api-demo.bybit.com", "testnet": "https://api-testnet.bybit.com"}
ENV_FILE = "data/.env"
RECV_WINDOW = "5000"


class VenueError(RuntimeError):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


# ------------------------------------------------------------------ key storage
def load_env(path: str = ENV_FILE) -> dict:
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def save_env(updates: dict, path: str = ENV_FILE) -> None:
    env = load_env(path)
    env.update({k: v for k, v in updates.items() if v is not None})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("# Tessera venue keys (demo / testnet only). Owner-only; never commit.\n")
        for k, v in env.items():
            f.write(f"{k}={v}\n")
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def key_status() -> dict:
    env = load_env()
    out = {}
    for v in ALLOWED:
        k = env.get(f"BYBIT_{v.upper()}_KEY", "")
        out[v] = {"configured": bool(k and env.get(f"BYBIT_{v.upper()}_SECRET")), "key_last4": k[-4:] if k else None}
    out["venue"] = env.get("TESSERA_VENUE", "demo")
    return out


# ------------------------------------------------------------------ client
class BybitClient:
    def __init__(self, venue: str, key: str | None = None, secret: str | None = None):
        if venue not in ALLOWED:
            raise VenueError(f"venue {venue!r} is not allowed (demo / testnet only)")
        env = load_env()
        self.venue = venue
        self.base = ALLOWED[venue]
        self._key = key or env.get(f"BYBIT_{venue.upper()}_KEY", "")
        self._secret = secret or env.get(f"BYBIT_{venue.upper()}_SECRET", "")
        self.latency_ms: list = []

    @property
    def configured(self) -> bool:
        return bool(self._key and self._secret)

    def _sign(self, ts: str, payload: str) -> str:
        return hmac.new(self._secret.encode(), (ts + self._key + RECV_WINDOW + payload).encode(), hashlib.sha256).hexdigest()

    def _req(self, method: str, path: str, params: dict | None = None) -> dict:
        if not self.configured:
            raise VenueError(f"no {self.venue} API keys configured")
        assert self.base in ALLOWED.values()           # belt and braces: never sign for another host
        ts = str(int(time.time() * 1000))
        if method == "GET":
            qs = urllib.parse.urlencode(params or {})
            url, body, payload = f"{self.base}{path}?{qs}" if qs else f"{self.base}{path}", None, qs
        else:
            payload = json.dumps(params or {}, separators=(",", ":"))
            url, body = f"{self.base}{path}", payload.encode()
        headers = {"X-BAPI-API-KEY": self._key, "X-BAPI-TIMESTAMP": ts, "X-BAPI-RECV-WINDOW": RECV_WINDOW,
                   "X-BAPI-SIGN": self._sign(ts, payload), "Content-Type": "application/json", "User-Agent": "tessera/0.3"}
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers, method=method), timeout=10) as r:
                d = json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise VenueError(f"HTTP {e.code} from {self.venue}") from None
        except OSError as e:
            raise VenueError(f"network error: {e}") from None
        finally:
            self.latency_ms.append((time.perf_counter() - t0) * 1000)
            self.latency_ms = self.latency_ms[-500:]
        if d.get("retCode") != 0:
            raise VenueError(f"{path}: {d.get('retMsg')} (code {d.get('retCode')})", d.get("retCode"))
        return d.get("result", {})

    # ---- account
    def wallet(self) -> dict:
        r = self._req("GET", "/v5/account/wallet-balance", {"accountType": "UNIFIED"})
        acc = (r.get("list") or [{}])[0]
        return {"equity": float(acc.get("totalEquity") or 0), "available": float(acc.get("totalAvailableBalance") or 0),
                "upnl": float(acc.get("totalPerpUPL") or 0)}

    def positions(self) -> list:
        r = self._req("GET", "/v5/position/list", {"category": "linear", "settleCoin": "USDT"})
        return [p for p in r.get("list", []) if float(p.get("size") or 0) > 0]

    def executions(self, symbol: str, limit: int = 50) -> list:
        return self._req("GET", "/v5/execution/list", {"category": "linear", "symbol": symbol, "limit": limit}).get("list", [])

    def closed_pnl(self, limit: int = 50) -> list:
        return self._req("GET", "/v5/position/closed-pnl", {"category": "linear", "limit": limit}).get("list", [])

    # ---- orders
    def order(self, symbol, side, qty, order_type="Limit", price=None, tif="IOC", reduce_only=False, link_id=None) -> dict:
        p = {"category": "linear", "symbol": symbol, "side": "Buy" if side > 0 else "Sell", "orderType": order_type,
             "qty": qty, "timeInForce": tif, "reduceOnly": reduce_only, "positionIdx": 0}
        if price is not None:
            p["price"] = price
        if link_id:
            p["orderLinkId"] = link_id
        return self._req("POST", "/v5/order/create", p)

    def set_stop(self, symbol, stop_price) -> dict:
        return self._req("POST", "/v5/position/trading-stop", {"category": "linear", "symbol": symbol, "positionIdx": 0,
                                                              "tpslMode": "Full", "stopLoss": stop_price, "slTriggerBy": "MarkPrice"})

    def cancel_all(self, symbol: str | None = None) -> dict:
        p = {"category": "linear"}
        if symbol:
            p["symbol"] = symbol
        else:
            p["settleCoin"] = "USDT"
        return self._req("POST", "/v5/order/cancel-all", p)

    def order_history(self, symbol: str, link_id: str) -> list:
        return self._req("GET", "/v5/order/realtime", {"category": "linear", "symbol": symbol, "orderLinkId": link_id}).get("list", [])
