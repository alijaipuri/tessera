"""Terminal API: live market data proxy + forecast harness state."""
from __future__ import annotations

import os
import time
from dataclasses import asdict

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse

from ..harness import data as D
from ..harness import report as R

router = APIRouter(prefix="/api/t")
STATE = {"engine": None, "harness": None, "error": None}
_cache: dict = {}


def _cached(key, ttl, fn):
    hit = _cache.get(key)
    now = time.time()
    if hit and now - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (now, val)
    return val


def start_engine() -> None:
    """Load the backfilled harness and start the live forward test (if enabled).
    With no saved state and TESSERA_AUTOSETUP=1 (the desktop app), first-run setup starts by itself."""
    from ..harness.store import load_state
    try:
        h = load_state()
    except Exception as e:  # noqa: BLE001
        STATE["error"] = f"could not load harness state: {e}"
        return
    if h is None:
        STATE["error"] = "No harness state yet. Run:  python -m tessera harness backfill"
        if os.environ.get("TESSERA_AUTOSETUP") == "1":
            start_setup()
        return
    _attach(h)


def _attach(h) -> None:
    from ..harness.live import LiveEngine
    eng = LiveEngine(h)
    STATE["harness"], STATE["engine"], STATE["error"] = h, eng, None
    if os.environ.get("TESSERA_LIVE", "1") != "0":
        eng.start()
    else:
        eng.status = "offline (TESSERA_LIVE=0)"


def start_setup() -> bool:
    from .. import firstrun
    return firstrun.start(after=_attach)


@router.get("/setup")
def setup_status():
    from .. import firstrun
    p = dict(firstrun.PROGRESS)
    t0 = p.pop("t0")
    return {**p, "needed": STATE["harness"] is None, "elapsed": round(time.time() - t0) if t0 else 0,
            "days": firstrun.DEFAULT_DAYS, "symbols": len(D.load_universe())}


@router.post("/setup")
def setup_begin():
    if STATE["harness"] is not None:
        raise HTTPException(409, "already set up")
    start_setup()
    return setup_status()


def _need():
    h, eng = STATE["harness"], STATE["engine"]
    if h is None:
        raise HTTPException(503, STATE["error"] or "harness not loaded")
    return h, eng


@router.get("/state")
def state():
    h, eng = STATE["harness"], STATE["engine"]
    if h is None:
        return {"ready": False, "error": STATE["error"], "universe": D.UNIVERSE}
    with eng.lock:
        t = h.n_processed
        pos = []
        for p in h.positions.values():
            last = (eng.quotes.get(p.symbol) or {}).get("last") or float(h.bars[p.symbol][t, 4])
            upnl = p.side * (last - p.entry) * p.qty
            pos.append({**asdict(p), "last": last, "upnl": upnl, "r_open": upnl / p.risk})
        equity = h.cash + sum(x["upnl"] for x in pos)
        tr = h.trades
        return {
            "ready": True, "universe": h.syms, "classes": D.ASSET_CLASS, "status": eng.status, "error": eng.last_error,
            "last_bar": int(h.ts[t]), "bars": int(len(h.ts)), "bars_live": eng.bars_live, "last_poll": eng.last_poll,
            "config": h.config_dict(), "killed": h.killed, "drift_paused": h.drift_paused, "training": eng.training,
            "auto": bool(eng.executor and eng.executor.auto), "venue": eng.executor.venue_name() if eng.executor else "paper",
            "run": h.run_id, "evo_champion": (h.evo.champion["id"] + " · " + h.evo.champion["label"]) if h.evo else None,
            "validated": h.validated, "weights": h.weights,
            "account": {"equity": equity, "cash": h.cash, "equity0": h.cfg.equity0, "day_pnl": h.day_pnl,
                        "open_risk": sum(p["risk"] for p in pos), "positions": len(pos),
                        "trades": len(tr), "wins": sum(1 for x in tr if x.pnl > 0),
                        "realised": sum(x.pnl for x in tr)},
            "positions": pos,
            "pending": [{"symbol": k, "side": v["side"], "price": v["decision_px"], "mode": v["mode"],
                         "entry_mode": v["entry_mode"]} for k, v in h.pending.items()],
        }


@router.get("/quotes")
def quotes():
    h, eng = STATE["harness"], STATE["engine"]
    if eng is not None and eng.all_tickers and time.time() * 1000 - eng.last_poll < 30_000:
        allt = eng.all_tickers
    else:
        allt = _cached("tickers", 4, D.tickers)
    uni = h.syms if h else D.UNIVERSE
    usdt = sorted((v for k, v in allt.items() if k.endswith("USDT")), key=lambda x: -x["turnover24"])
    return {"watch": [allt[s] for s in uni if s in allt], "map": usdt[:int(os.environ.get("TF_MAP", 60))],
            "ts": int(time.time() * 1000)}


@router.get("/candles")
def candles(symbol: str, tf: str = "5", limit: int = 600):
    if tf not in D.BAR_MS:
        raise HTTPException(400, "bad tf")
    limit = max(1, min(1000, limit))
    k = _cached(("k", symbol, tf, limit), 5 if tf in ("1", "5") else 20, lambda: D.klines(symbol, tf, limit))
    return {"symbol": symbol, "tf": tf, "bars": k.tolist()}


@router.get("/book")
def book(symbol: str):
    return _cached(("b", symbol), 1.5, lambda: D.orderbook(symbol, 50))


@router.get("/tape")
def tape(symbol: str):
    return _cached(("tp", symbol), 2, lambda: D.recent_trades(symbol, 40))


@router.get("/forecast")
def forecast(symbol: str):
    h, eng = _need()
    if symbol not in h.syms:
        raise HTTPException(404, "symbol not in harness universe")
    with eng.lock:
        return JSONResponse(R.forecast_card(h, symbol))


@router.get("/markers")
def markers(symbol: str):
    h, eng = _need()
    if symbol not in h.syms:
        return {"decisions": [], "trades": [], "position": None}
    with eng.lock:
        return JSONResponse(R.markers(h, symbol))


@router.get("/eval")
def evaluation(model: str = "evo", run: int | None = None):
    h, eng = _need()
    if model not in h.cfg.models:
        raise HTTPException(404, "unknown model")
    with eng.lock:
        key = ("eval", model, h.n_processed, run)
        return JSONResponse(_cached(key, 600, lambda: R.eval_report(h, model, run)))


@router.get("/valid")
def validation():
    h, eng = _need()
    with eng.lock:
        return JSONResponse(_cached(("valid", h.n_processed, h.cfg.primary), 600, lambda: R.valid_report(h)))


@router.get("/trades")
def trades():
    h, eng = _need()
    with eng.lock:
        return JSONResponse(R.trades_report(h))


@router.get("/events")
def events(limit: int = 300):
    h, eng = _need()
    with eng.lock:
        return {"events": h.events[-limit:][::-1]}


@router.post("/control")
def control(body: dict = Body(...)):
    h, eng = _need()
    out = eng.control(kill=body.get("kill"), mode=body.get("mode"), primary=body.get("primary"), auto=body.get("auto"))
    st = state()
    st["control"] = out
    return st


@router.get("/decisions")
def decisions(bars: int = 6):
    """Decision blotter: the primary model's verdict for every symbol on the last bars."""
    import numpy as np
    from ..harness.quant import TARGET
    h, eng = _need()
    rows = []
    with eng.lock:
        m = h.cfg.primary
        t1 = h.n_processed
        for t in range(t1, max(-1, t1 - bars), -1):
            for i, s in enumerate(h.syms):
                ev = h.ev[i, t]
                if not np.isfinite(ev).any():
                    continue
                d = int(h.decision[i, t])
                rows.append({
                    "t": int(h.ts[t]), "symbol": s, "ev_long": float(ev[0]), "ev_short": float(ev[1]),
                    "p_long": float(h.C[m]["long"][i, t, TARGET]), "p_short": float(h.C[m]["short"][i, t, TARGET]),
                    "p_up": float(h.C[m]["dir"][i, t, 1]),
                    "action": {1: "LONG", -1: "SHORT", 2: "EXPLORE LONG", -2: "EXPLORE SHORT"}.get(d, "PASS"),
                    "reason": h.reason.get((i, t)) or ("" if d else "—"), "validated": h.validated[s],
                })
    return {"rows": rows, "model": m}
