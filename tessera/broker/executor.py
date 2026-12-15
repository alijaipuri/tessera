"""
Venue executor: mirrors the harness's positions onto Bybit Demo Trading / Testnet.

* Observe-only by default. AUTO-TRADE must be switched on, and keys configured.
* Entry: IOC limit capped `max_entry_slip_bps` past the decision price, so a thin
  or moving book cannot fill us far away. The filled quantity is what counts.
* Protection: an exchange backstop stop (mark price) at 1.5× the bracket distance
  covers the bot being offline. The bracket's real stop is *managed*: the harness
  decides on mainnet prices and the exit is a reduce-only IOC that widens step by
  step until filled. The target rests as a reduce-only limit.
* Break-even moves the managed stop; the backstop is moved to entry too.
* Kill switch: cancel every bot order and flatten every bot position. Positions
  opened by hand are listed but never touched (except by KILL).
* Every venue fill is booked next to the paper model ("cost realism"): the
  harness keeps its own P&L at the worse of the two, and the venue numbers are kept
  separately for audit.
All network calls run on a worker thread so the decision loop never blocks.
"""
from __future__ import annotations

import math
import queue
import threading
import time
import uuid

from .bybit import BybitClient, VenueError, key_status, load_env


def _round_step(x: float, step: float, mode: str = "down") -> float:
    n = x / step
    n = math.floor(n + 1e-9) if mode == "down" else math.ceil(n - 1e-9) if mode == "up" else round(n)
    return round(n * step, 12)


class Executor:
    def __init__(self, venue: str, instruments: dict, log, max_entry_slip_bps: float = 10.0):
        self.client = BybitClient(venue)
        self.venue = venue
        self.instr = instruments            # symbol -> {tick, step, min_qty}
        self.log = log
        self.auto = False
        self.slip_bps = max_entry_slip_bps
        self.q: queue.Queue = queue.Queue()
        self.bot_orders: dict = {}          # symbol -> {"link": ..., "tp_link": ..., "qty": ...}
        self.fills: list = []               # venue fill records for audit
        self.status = "observe-only"
        self.last_error = None
        self.account: dict = {}
        threading.Thread(target=self._worker, daemon=True, name="tessera-exec").start()

    def venue_name(self) -> str:
        return f"bybit-{self.venue}" if self.auto else "paper"

    # ------------------------------------------------------------------ harness hooks (decision thread)
    def on_open(self, p) -> None:
        if self.auto and self.client.configured:
            self.q.put(("open", p.symbol, p.side, p.qty, p.decision_px or p.entry, p.stop0, p.target))

    def on_close(self, p, reason: str) -> None:
        if self.auto and self.client.configured and p.symbol in self.bot_orders:
            self.q.put(("close", p.symbol, p.side, reason))

    def on_break_even(self, symbol: str, price: float) -> None:
        if self.auto and symbol in self.bot_orders:
            self.q.put(("stop", symbol, price))

    def kill(self) -> None:
        self.q.put(("kill",))

    # ------------------------------------------------------------------ worker
    def _worker(self):
        while True:
            job = self.q.get()
            try:
                getattr(self, "_do_" + job[0])(*job[1:])
                self.last_error = None
            except VenueError as e:
                self.last_error = str(e)
                self.log("error", f"{self.venue.upper()} {job[0]}: {e}")
            except Exception as e:  # noqa: BLE001
                self.last_error = f"{type(e).__name__}: {e}"
                self.log("error", f"{self.venue.upper()} {job[0]}: {self.last_error}")

    def _do_open(self, symbol, side, qty, ref_px, stop_px, target_px):
        ins = self.instr[symbol]
        q = _round_step(qty, ins["step"])
        if q < ins["min_qty"]:
            self.log("warn", f"{symbol}: size {qty:.6g} below venue minimum {ins['min_qty']}; not sent")
            return
        cap = ref_px * (1 + side * self.slip_bps * 1e-4)
        cap = _round_step(cap, ins["tick"], "down" if side > 0 else "up")
        link = f"px-{uuid.uuid4().hex[:16]}"
        t0 = time.time()
        self.client.order(symbol, side, f"{q:g}", "Limit", f"{cap:g}", "IOC", link_id=link)
        filled, avg = 0.0, None
        for _ in range(10):
            ex = [e for e in self.client.executions(symbol, 20) if e.get("orderLinkId") == link]
            if ex:
                filled = sum(float(e["execQty"]) for e in ex)
                avg = sum(float(e["execQty"]) * float(e["execPrice"]) for e in ex) / filled
                break
            time.sleep(0.3)
        if filled <= 0:
            self.log("warn", f"{self.venue.upper()} {symbol}: IOC entry not filled within cap {cap:g}")
            return
        dist = abs(avg - stop_px)
        backstop = _round_step(avg - side * 1.5 * dist, ins["tick"], "round")
        self.client.set_stop(symbol, f"{backstop:g}")
        tp_link = f"px-{uuid.uuid4().hex[:16]}"
        tp = _round_step(target_px, ins["tick"], "round")
        self.client.order(symbol, -side, f"{filled:g}", "Limit", f"{tp:g}", "GTC", reduce_only=True, link_id=tp_link)
        self.bot_orders[symbol] = {"link": link, "tp_link": tp_link, "qty": filled, "side": side, "avg": avg}
        rec = {"t": int(time.time() * 1000), "symbol": symbol, "action": "open", "side": side, "qty": filled, "price": avg,
               "ref": ref_px, "slip_bps": side * (avg / ref_px - 1) * 1e4, "latency_ms": (time.time() - t0) * 1000}
        self.fills.append(rec)
        self.log("trade", f"{self.venue.upper()} filled {symbol} {'BUY' if side > 0 else 'SELL'} {filled:g} @ {avg:.6g} "
                          f"(slip {rec['slip_bps']:+.1f}bp) · backstop {backstop:g} · TP {tp:g}")

    def _do_close(self, symbol, side, reason, chase_bps=(5, 15, 40, 100)):
        o = self.bot_orders.pop(symbol, None)
        if o is None:
            return
        self.client.cancel_all(symbol)
        if reason == "target":
            return                           # the resting reduce-only target did the exit
        ins = self.instr[symbol]
        pos = [p for p in self.client.positions() if p["symbol"] == symbol]
        if not pos:
            return
        size = float(pos[0]["size"])
        mark = float(pos[0].get("markPrice") or o["avg"])
        for bps in chase_bps:                # reduce-only IOC, widening step by step
            px = _round_step(mark * (1 - side * bps * 1e-4), ins["tick"], "round")
            self.client.order(symbol, -side, f"{size:g}", "Limit", f"{px:g}", "IOC", reduce_only=True)
            time.sleep(0.4)
            pos = [p for p in self.client.positions() if p["symbol"] == symbol]
            if not pos:
                self.fills.append({"t": int(time.time() * 1000), "symbol": symbol, "action": f"close:{reason}",
                                   "side": -side, "qty": size, "price": px, "chase_bps": bps})
                self.log("trade", f"{self.venue.upper()} closed {symbol} ({reason}) within {bps}bp")
                return
            size = float(pos[0]["size"])
        self.log("error", f"{self.venue.upper()} {symbol}: exit not complete after chasing {chase_bps[-1]}bp; backstop remains")

    def _do_stop(self, symbol, price):
        ins = self.instr[symbol]
        self.client.set_stop(symbol, f"{_round_step(price, ins['tick'], 'round'):g}")

    def _do_kill(self):
        if not self.client.configured:
            return
        self.client.cancel_all()
        # KILL is the one action that also flattens positions opened by hand (as documented)
        for p in self.client.positions():
            side = 1 if p["side"] == "Buy" else -1
            self.client.order(p["symbol"], -side, p["size"], "Market", None, "IOC", reduce_only=True)
        self.bot_orders.clear()
        self.log("warn", f"{self.venue.upper()}: KILL: cancelled orders and flattened positions")

    def refresh(self) -> dict:
        if not self.client.configured:
            self.account = {"configured": False}
            return self.account
        try:
            w = self.client.wallet()
            pos = self.client.positions()
            self.account = {"configured": True, **w, "positions": [
                {"symbol": p["symbol"], "side": p["side"], "size": float(p["size"]), "avg": float(p["avgPrice"]),
                 "upnl": float(p.get("unrealisedPnl") or 0), "stop": p.get("stopLoss"), "bot": p["symbol"] in self.bot_orders}
                for p in pos], "api_latency_ms": (sum(self.client.latency_ms[-20:]) / max(1, len(self.client.latency_ms[-20:])))}
        except VenueError as e:
            self.account = {"configured": True, "error": str(e)}
        return self.account

    def info(self) -> dict:
        return {"venue": self.venue, "auto": self.auto, "configured": self.client.configured, "keys": key_status(),
                "status": "AUTO-TRADE" if self.auto else "observe-only", "last_error": self.last_error,
                "open_bot_orders": list(self.bot_orders), "fills": self.fills[-50:][::-1], "account": self.account}


def make_executor(instruments: dict, log, slip_bps: float) -> Executor:
    venue = load_env().get("TESSERA_VENUE", "demo")
    return Executor(venue if venue in ("demo", "testnet") else "demo", instruments, log, slip_bps)
