"""
Live dashboard server. Each browser connection owns a simulation session that
is stepped in (scaled) real time and streamed over a WebSocket at ~20 fps.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..book import BUY, SELL
from ..itch import fmt_ns
from ..sim import MARKOUT_HORIZONS, LatencyConfig, MarketConfig, MarketSimulator
from ..strategy import FEATURES, GLFTMarketMaker, MMParams

STATIC = Path(__file__).parent / "static"
REPORTS = Path.cwd() / "reports"
FPS = 20
LAT_BINS = np.logspace(2, 5, 31)  # 100 ns .. 100 µs

from contextlib import asynccontextmanager

import os

from .api_auth import AccessControl
from .api_auth import router as auth_router
from .api_ext import router as ext_router
from .api_ext import start_alerts, start_micro
from .terminal import router as terminal_router
from .terminal import start_engine


@asynccontextmanager
async def lifespan(_app):
    start_engine()
    start_micro()
    start_alerts()
    yield


app = FastAPI(title="Tessera", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(AccessControl)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.include_router(auth_router)
app.include_router(terminal_router)
app.include_router(ext_router)


@app.get("/")
def index():
    return FileResponse(STATIC / "term" / "index.html")


@app.get("/hft")
def hft():
    return FileResponse(STATIC / "hft.html")


@app.get("/api/reports")
def reports():
    out = {}
    for name in ("research", "latency", "backtest"):
        p = REPORTS / f"{name}.json"
        if p.exists():
            out[name] = json.loads(p.read_text())
    return JSONResponse(out)


class Toggle:
    """Wraps the strategy so the UI can switch it off (it then pulls its quotes)."""

    def __init__(self, inner):
        self.inner = inner
        self.enabled = True

    def on_market(self, s):
        q = self.inner.on_market(s)
        return q if self.enabled else (None, 0, None, 0)


MARKET_KEYS = {"toxicity", "sigma", "jump_rate", "n_snipers", "sniper_latency_us", "market_rate",
               "limit_rate", "lp_info"}
STRAT_KEYS = {"gamma", "quote_lots", "max_lots", "alpha_mode", "tox_widen", "use_news"}


class LiveSession:
    def __init__(self, seed: int = 7, market: dict | None = None, params: dict | None = None,
                 latency_us: float = 50.0):
        self.market_cfg = MarketConfig(seed=seed, **(market or {}))
        self.params = MMParams(**(params or {}))
        self.latency_us = latency_us
        self.strategy = GLFTMarketMaker(self.params)
        self.toggle = Toggle(self.strategy)
        self.sim = MarketSimulator(self.market_cfg, strategy=self.toggle,
                                   latency=LatencyConfig(latency_us / 2, latency_us / 2),
                                   collect_prints=True)
        self.running = True
        self.speed = 1.0
        self.frame_no = 0
        self.last_jump_t = 0
        self.last_events = 0
        self.last_wall = time.perf_counter()
        self.eps = 0.0
        self.sim_eps = 0.0
        self.cached_stats = {}
        self.cached_lat = {}

    # ------------------------------------------------------------ controls
    def command(self, msg: dict) -> None:
        cmd = msg.get("cmd")
        if cmd == "pause":
            self.running = False
        elif cmd == "play":
            self.running = True
        elif cmd == "speed":
            self.speed = float(max(0.1, min(50.0, msg["value"])))
        elif cmd == "shock":
            self.sim.shock(float(msg.get("ticks", 2.0)))
        elif cmd == "mm":
            self.toggle.enabled = bool(msg.get("on", True))
        elif cmd == "set":
            k, v = msg["key"], msg["value"]
            if k in MARKET_KEYS:
                setattr(self.sim.cfg, k, int(v) if k == "n_snipers" else float(v))
            elif k in STRAT_KEYS:
                if k == "alpha_mode":
                    v = str(v)
                elif k == "use_news":
                    v = bool(v)
                elif k in ("quote_lots", "max_lots"):
                    v = int(v)
                else:
                    v = float(v)
                setattr(self.strategy.p, k, v)
            elif k == "latency_us":
                self.latency_us = float(v)
                self.sim.lat.feed_us = self.sim.lat.order_us = float(v) / 2

    def config(self) -> dict:
        c, p = self.sim.cfg, self.strategy.p
        return {
            "toxicity": c.toxicity, "sigma": c.sigma, "jump_rate": c.jump_rate, "n_snipers": c.n_snipers,
            "sniper_latency_us": c.sniper_latency_us, "lp_info": c.lp_info,
            "gamma": p.gamma, "quote_lots": p.quote_lots, "max_lots": p.max_lots,
            "alpha_mode": p.alpha_mode, "tox_widen": p.tox_widen, "use_news": p.use_news,
            "latency_us": self.latency_us, "speed": self.speed, "running": self.running,
            "mm": self.toggle.enabled, "seed": c.seed, "symbol": c.symbol,
            "features": list(FEATURES), "markout_h": list(MARKOUT_HORIZONS),
        }

    # ------------------------------------------------------------- stepping
    def step(self, wall_dt: float) -> None:
        if self.running:
            self.sim.run_for(wall_dt * self.speed)

    def frame(self) -> dict:
        sim, book, acct = self.sim, self.sim.book, self.sim.account
        self.frame_no += 1
        tick = sim.cfg.tick
        mid = book.mid()

        mm_prices = {}
        mm = {}
        for side, key in ((BUY, "bid"), (SELL, "ask")):
            oid = sim.mm_orders[side]
            o = book.orders.get(oid) if oid is not None else None
            if o is not None:
                mm[key] = {"px": o.price / tick, "qty": o.qty, "ahead": book.queue_ahead(oid)}
                mm_prices[(side, o.price)] = True
            else:
                mm[key] = None
        bids, asks = book.depth(30)
        depth = {
            "bids": [[p / tick, q, n, 1 if (BUY, p) in mm_prices else 0] for p, q, n in bids],
            "asks": [[p / tick, q, n, 1 if (SELL, p) in mm_prices else 0] for p, q, n in asks],
        }
        prints = [[(t - sim.t) / 1e9, s, p / tick, q, 1 if m else 0] for (t, s, p, q, m) in sim.prints[-300:]]
        sim.prints.clear()
        news = [[(t - sim.t) / 1e9, j] for (t, j) in sim.jumps if t > self.last_jump_t]
        if sim.jumps:
            self.last_jump_t = max(self.last_jump_t, sim.jumps[-1][0])

        now = time.perf_counter()
        if self.frame_no % 5 == 1 or not self.cached_stats:
            st = acct.stats(mid)
            st["markouts_ticks"] = [st["markouts_ticks"][h] for h in MARKOUT_HORIZONS]
            self.cached_stats = st
            lat = np.fromiter(sim.engine_lat_ns, dtype=np.int64)
            if len(lat):
                h, _ = np.histogram(np.clip(lat, LAT_BINS[0], LAT_BINS[-1]), LAT_BINS)
                self.cached_lat = {
                    "p50": float(np.percentile(lat, 50)), "p99": float(np.percentile(lat, 99)),
                    "p999": float(np.percentile(lat, 99.9)), "max": float(lat.max()),
                    "hist": h.tolist(), "edges": LAT_BINS.tolist(),
                }
            dt = now - self.last_wall
            if dt > 0:
                self.sim_eps = (sim.events - self.last_events) / dt
            self.last_events, self.last_wall = sim.events, now
        pnl = acct.pnl(mid) if mid is not None else (0, 0, 0, 0)
        stt = self.strategy.state
        return {
            "type": "frame",
            "t": sim.t / 1e9, "clock": fmt_ns(sim.t)[:12], "running": self.running, "speed": self.speed,
            "fv": sim.fv, "mid": mid / tick if mid else None,
            "depth": depth, "mm": mm, "prints": prints, "news": news,
            "pnl": {"total": pnl[0], "spread": pnl[1], "rebates": pnl[2], "inventory": pnl[3]},
            "position": acct.position, "lot": sim.cfg.lot,
            "stats": self.cached_stats, "lat": self.cached_lat,
            "strat": {k: stt.get(k) for k in ("reservation", "alpha", "half_spread", "c1", "c2", "sigma",
                                              "kappa", "A", "q", "toxicity", "imbalance", "micro_dev", "ofi",
                                              "trade_flow", "rls_w", "rls_r2", "rls_n", "news_adj",
                                              "bid_target", "ask_target", "fit_points")},
            "events": sim.events, "eps": self.sim_eps, "resting": len(book),
            "mm_on": self.toggle.enabled,
        }


MAX_SIMS = int(os.environ.get("TESSERA_MAX_SIMS", "4"))   # each simulator tab costs a CPU core
_sims = {"n": 0}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    if _sims["n"] >= MAX_SIMS:
        await ws.send_text(json.dumps({"type": "busy", "detail": f"simulator is at capacity ({MAX_SIMS} sessions); try again shortly"}))
        await ws.close(code=4429)
        return
    _sims["n"] += 1
    try:
        await _run_sim(ws)
    finally:
        _sims["n"] -= 1


async def _run_sim(ws: WebSocket):
    session = LiveSession()
    await ws.send_text(json.dumps({"type": "init", "config": session.config()}))

    async def receiver():
        nonlocal session
        while True:
            msg = await ws.receive_json()
            if msg.get("cmd") == "reset":
                cfg = session.config()
                keep_m = {k: cfg[k] for k in MARKET_KEYS if k in cfg}
                keep_p = {k: cfg[k] for k in STRAT_KEYS}
                session = LiveSession(int(msg.get("seed", cfg["seed"] + 1)), keep_m, keep_p, cfg["latency_us"])
                session.speed = cfg["speed"]
                await ws.send_text(json.dumps({"type": "init", "config": session.config()}))
            else:
                session.command(msg)
                if msg.get("cmd") in ("set", "speed", "pause", "play", "mm"):
                    await ws.send_text(json.dumps({"type": "config", "config": session.config()}))

    recv = asyncio.create_task(receiver())
    period = 1.0 / FPS
    last = time.perf_counter()
    try:
        while not recv.done():
            now = time.perf_counter()
            session.step(min(0.25, now - last))
            last = now
            await ws.send_text(json.dumps(session.frame(), separators=(",", ":")))
            await asyncio.sleep(max(0.0, period - (time.perf_counter() - now)))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        recv.cancel()
