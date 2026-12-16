"""
Live forward test against the real market (Bybit public data).

A background thread polls tickers every few seconds (marks positions, resolves
brackets and break-even on price, fills or expires resting maker entries), and on
every newly closed 5-minute bar appends the bars, recomputes state, asks every
model every question, decides, and trades: on paper by default, or mirrored to
Bybit Demo Trading / Testnet when AUTO-TRADE is on and keys are configured.

Heavy work (retraining several models) runs *outside* the lock so the terminal
stays responsive; this thread is the only writer of harness state.
"""
from __future__ import annotations

import threading
import time
import traceback
import urllib.request
import json

import numpy as np

from . import data as D
from .store import save_state

BAR_MS = 300_000


def instruments(symbols) -> dict:
    out = {}
    try:
        req = urllib.request.Request("https://api.bybit.com/v5/market/instruments-info?category=linear&limit=1000",
                                     headers={"User-Agent": "tessera"})
        rows = json.loads(urllib.request.urlopen(req, timeout=10).read())["result"]["list"]
        for r in rows:
            if r["symbol"] in symbols:
                out[r["symbol"]] = {"tick": float(r["priceFilter"]["tickSize"]), "step": float(r["lotSizeFilter"]["qtyStep"]),
                                    "min_qty": float(r["lotSizeFilter"]["minOrderQty"])}
    except Exception:  # noqa: BLE001
        pass
    return out


def book_walk(symbol: str, usd: float) -> dict:
    """Average fill price for a market order of `usd` notional on each side (top 50 levels)."""
    b = D.orderbook(symbol, 50)
    out = {}
    for side, levels in ((1, b["asks"]), (-1, b["bids"])):
        rem, cost, qty = usd, 0.0, 0.0
        for px, q in levels:
            take = min(rem, px * q)
            cost += take
            qty += take / px
            rem -= take
            if rem <= 0:
                break
        out[side] = cost / qty if qty and rem <= 0 else None
    return out


class LiveEngine:
    def __init__(self, harness, poll_s: float = 4.0):
        self.h = harness
        self.poll_s = poll_s
        self.lock = threading.RLock()
        self.quotes: dict = {}
        self.all_tickers: dict = {}
        self.status = "starting"
        self.last_error = None
        self.last_poll = 0
        self.bars_live = 0
        self.training = False
        self._stop = threading.Event()
        self._thread = None
        self._last_save = time.time()
        self._last_funding = 0.0
        self.executor = None
        from ..riskgate import Gateway
        self.gate = Gateway(on_breach=self._gate_breach)
        self.gate.context = self._gate_ctx
        self._breach = None
        from .ledger import Ledger
        self.ledger = Ledger()
        try:
            from ..broker.executor import make_executor
            self.executor = make_executor(instruments(set(harness.syms)), self._log, harness.cfg.max_entry_slip_bps)
        except Exception as e:  # noqa: BLE001
            self.last_error = f"executor unavailable: {e}"

    def _log(self, level, text):
        with self.lock:
            self.h.log(level, text, int(time.time() * 1000))

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="harness-live", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # ---------------------------------------------------------------- loop
    def _run(self) -> None:
        try:
            self._catch_up()
        except Exception as e:  # noqa: BLE001
            self._fail(e)
        while not self._stop.is_set():
            try:
                self._poll()
                self.status = "live"
            except Exception as e:  # noqa: BLE001
                self._fail(e)
            self._stop.wait(self.poll_s)

    def _fail(self, e: Exception) -> None:
        self.status = "error"
        self.last_error = f"{type(e).__name__}: {e}"
        self._log("error", f"live loop: {self.last_error}")
        traceback.print_exc()

    def _refresh_funding(self) -> None:
        if time.time() - self._last_funding < 1800:
            return
        f = {}
        for s in self.h.syms:
            try:
                f[s] = D.funding_history(s, int(self.h.ts[0]))
            except Exception:  # noqa: BLE001
                pass
        with self.lock:
            self.h.funding.update(f)
        self._last_funding = time.time()

    def _advance(self, panel: dict, live_quotes=None) -> int:
        """Append bars and run them. Retraining (slow) happens before taking the lock."""
        h = self.h
        with self.lock:
            n0 = len(h.ts)
            added = h.append_bars(panel)
        if not added:
            return 0
        if not h.models or n0 - h.last_train >= h.cfg.retrain_every:
            self.training = True
            try:
                h._train(n0)              # writes only model objects / weights, swapped in atomically
            finally:
                self.training = False
        with self.lock:
            h.run_block(n0, len(h.ts), live_quotes=live_quotes, now_ms=int(time.time() * 1000) if live_quotes else None)
            if live_quotes is not None:
                # only forecasts issued live, before their outcome exists, go into the verifiable ledger
                # (catch-up bars after a restart are excluded: their outcomes may already be known)
                try:
                    self.ledger.append_bars(h, n0, len(h.ts))
                except Exception as e:  # noqa: BLE001
                    h.log("error", f"ledger write failed: {e}")
        return added

    def _catch_up(self) -> None:
        """Process bars closed since the backfill ended (fills at next open, like the backfill)."""
        self.status = "catching up"
        self._refresh_funding()
        panel = {s: D.history(s, 3) for s in self.h.syms}
        added = self._advance(panel)
        if added:
            self._log("info", f"Catch-up: {added} bars since last run")
        with self.lock:
            self.h.executor = self.executor
            self.h.gate = self.gate
        self._log("info", "Live forward test started: Bybit public data, "
                          + ("paper execution" if not (self.executor and self.executor.auto) else "venue execution"))

    def _poll(self) -> None:
        now = int(time.time() * 1000)
        tk = D.tickers()
        with self.lock:
            self.all_tickers = tk
            self.quotes = {s: tk[s] for s in self.h.syms if s in tk}
            self.last_poll = now
            for s, q in self.quotes.items():
                self.h.on_price(s, q["last"], now)
                self.h.on_live_price_pending(s, q["bid"], q["ask"], now)
        if now >= int(self.h.ts[-1]) + 2 * BAR_MS + 3000:
            self._refresh_funding()
            panel = {}
            for s in self.h.syms:
                k = D.klines(s, "5", 6)
                panel[s] = k[k[:, 0] + BAR_MS <= now]      # closed bars only
            lq = {}
            for s, q in self.quotes.items():
                lq[s] = dict(q)
                try:   # realistic taker slippage: walk the live book for a typical ticket
                    lq[s]["walk"] = book_walk(s, min(self.h.cfg.max_notional, 0.5 * self.h.cfg.max_leverage * self.h.cash))
                except Exception:  # noqa: BLE001
                    pass
            self.bars_live += self._advance(panel, live_quotes=lq)
        if self._breach:
            why, self._breach = self._breach, None
            if not self.h.killed:
                self.control(kill=True)
                self._log("warn", "Risk gateway tripped the kill switch: " + why)
        if self.executor and self.executor.client.configured and now % 60_000 < self.poll_s * 1000:
            self.executor.refresh()
        if time.time() - self._last_save > 900:
            with self.lock:
                save_state(self.h)
            self._last_save = time.time()

    # ---------------------------------------------------------------- risk gateway
    def _gate_breach(self, why):
        self._breach = why                       # acted on after the bar loop, never mid-iteration

    def _gate_ctx(self, s):
        h = self.h
        last = {k: (q.get("last") or 0) for k, q in self.quotes.items()}
        gross = sum(abs(p.qty * (last.get(p.symbol) or p.entry)) for p in h.positions.values())
        return {"killed": h.killed, "universe": set(h.syms), "quote": self.quotes.get(s),
                "quote_age_s": (time.time() * 1000 - self.last_poll) / 1000 if self.last_poll else None,
                "equity": h._equity(len(h.ts) - 1), "gross_notional": gross,
                "day_pnl": h.day_pnl, "day_start_equity": getattr(h, "day_start_equity", None)}

    # ---------------------------------------------------------------- control
    def control(self, kill=None, mode=None, primary=None, auto=None, config=None, new_run=None) -> dict:
        out = {}
        with self.lock:
            h = self.h
            now = int(time.time() * 1000)
            if kill is not None and bool(kill) != h.killed:
                h.killed = bool(kill)
                if h.killed:
                    h.close_all("kill")
                    if self.executor:
                        self.executor.auto = False
                        self.executor.kill()
                h.log("warn" if h.killed else "info", "KILL SWITCH ENGAGED: positions flattened, no new trades"
                      if h.killed else "Kill switch released", now)
            if mode in ("strict", "explore") and mode != h.cfg.mode:
                h.cfg.mode = mode
                h.log("info", f"Mode → {mode}", now)
            if primary in h.cfg.models and primary != h.cfg.primary:
                h.cfg.primary = primary
                h.log("info", f"Primary model → {primary}", now)
            if auto is not None and self.executor:
                if auto and not self.executor.client.configured:
                    out["error"] = "no API keys for the selected demo/testnet venue"
                elif auto and h.killed:
                    out["error"] = "release the kill switch first"
                else:
                    self.executor.auto = bool(auto)
                    h.log("warn" if auto else "info", f"AUTO-TRADE {'ON' if auto else 'OFF'} "
                          f"(Bybit {self.executor.venue}, demo funds)", now)
            if config:
                changed = []
                for k, v in config.items():
                    if k in EDITABLE and hasattr(h.cfg, k):
                        cur = getattr(h.cfg, k)
                        try:
                            v = type(cur)(v) if not isinstance(cur, tuple) else tuple(v)
                        except (TypeError, ValueError):
                            continue
                        if v != cur:
                            setattr(h.cfg, k, v)
                            changed.append(f"{k}={v}")
                if changed:
                    h.log("info", "Config: " + ", ".join(changed), now)
                    out["changed"] = changed
            if new_run:
                out["run_started"] = h.new_run(str(new_run)[:80])
                if not out["run_started"]:
                    out["error"] = "close open positions before starting a new run"
        return out


EDITABLE = {"min_edge_r", "min_dir_margin", "trade_trigger", "require_big_move", "allowed_regimes", "drift_action",
            "entry_mode", "max_entry_slip_bps", "be_trigger_r", "be_offset_bps", "funding", "risk_pct",
            "explore_risk_mult", "dynamic_sizing", "dd_throttle", "max_positions", "max_same_side", "max_open_risk",
            "max_leverage", "max_notional", "daily_loss_limit", "taker_fee", "maker_fee", "slippage", "ph_lambda"}
