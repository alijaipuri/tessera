"""
Extended terminal API: multi-venue microstructure, tick alpha, shadow market maker,
derivatives, liquidation & block tape, news, universe, evolution, ASK, venue
execution (demo/testnet), runs, config and the Markdown report.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import asdict

import numpy as np
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from ..harness import data as D
from ..harness import report as R
from .terminal import STATE, _cached, _need

router = APIRouter(prefix="/api/x")
MICRO = {"hub": None, "engine": None, "news": None, "error": None}


def _clean(o):
    return R._clean(o)


def start_micro() -> None:
    """Start the multi-venue feed hub + microstructure engine and the news book."""
    if os.environ.get("TESSERA_MICRO", "1") == "0":
        MICRO["error"] = "disabled (TESSERA_MICRO=0)"
        return
    try:
        from ..feeds.hub import Hub
        from ..micro.engine import MicroEngine
        h = STATE.get("harness")
        uni = tuple(h.syms) if h else tuple(D.UNIVERSE)
        log = (lambda lvl, txt, t=None: h.log(lvl, txt, t)) if h else None
        hub = Hub(coins=("BTC", "ETH", "SOL"), bybit_universe=uni).start()
        MICRO["hub"] = hub
        MICRO["engine"] = MicroEngine(hub, log=log, shadow_coin="SOL").start()
    except Exception as e:  # noqa: BLE001
        MICRO["error"] = f"{type(e).__name__}: {e}"
    from ..harness.news import NewsBook
    MICRO["news"] = NewsBook()

    def news_loop():
        while True:
            try:
                h = STATE.get("harness")
                MICRO["news"].refresh(h.bars.get("BTCUSDT") if h else D.klines("BTCUSDT", "5", 600))
            except Exception:  # noqa: BLE001
                pass
            time.sleep(120)
    threading.Thread(target=news_loop, daemon=True, name="tessera-news").start()


def _me():
    me = MICRO["engine"]
    if me is None:
        raise HTTPException(503, MICRO["error"] or "microstructure engine not running")
    return me


# ------------------------------------------------------------------ microstructure
@router.get("/micro/status")
def micro_status():
    return JSONResponse(_clean(_me().status()))


@router.get("/micro/book")
def micro_book(coin: str = "BTC"):
    return JSONResponse(_clean(_me().book(coin)))


@router.get("/micro/flow")
def micro_flow(coin: str = "BTC"):
    return JSONResponse(_clean(_cached(("flow", coin), 2, lambda: _me().flow(coin))))


@router.get("/micro/leadlag")
def micro_leadlag(coin: str = "BTC"):
    return JSONResponse(_clean(_cached(("ll", coin), 3, lambda: _me().leadlag(coin))))


@router.get("/micro/venues")
def micro_venues(coin: str = "BTC"):
    return JSONResponse(_clean(_me().venues(coin)))


@router.get("/micro/series")
def micro_series(coin: str = "BTC", seconds: int = 300):
    return JSONResponse(_clean(_me().series(coin, seconds)))


@router.get("/micro/alpha")
def micro_alpha(coin: str = "BTC"):
    me = _me()
    return JSONResponse(_clean(_cached(("alpha", coin), 2, lambda: me.alpha[coin].report())))


@router.get("/micro/shadow")
def micro_shadow():
    me = _me()
    top = me.hub.books[me.shadow_coin].top()
    mid = (top[0] + top[2]) / 2 if top and top[0] and top[2] else None
    with me.lock:
        rep = me.shadow.report(mid)
    return JSONResponse(_clean({**rep, "params": asdict(me.shadow.p)}))


@router.post("/micro/shadow")
def micro_shadow_params(body: dict = Body(...)):
    me = _me()
    with me.lock:
        for k, v in body.items():
            if hasattr(me.shadow.p, k) and k != "coin":
                cur = getattr(me.shadow.p, k)
                setattr(me.shadow.p, k, type(cur)(v))
        if body.get("reset"):
            me.shadow.reset()
    return micro_shadow()


# ------------------------------------------------------------------ derivatives & tapes
@router.get("/derivs")
def derivs(symbol: str = "BTCUSDT"):
    def build():
        start = int(time.time() * 1000) - 30 * 86_400_000
        f = D.funding_history(symbol, start)
        oi = D.oi_history(symbol) if hasattr(D, "oi_history") else []
        ls = D.ratio_history(symbol) if hasattr(D, "ratio_history") else []
        tk = (MICRO["hub"].tickers.get(symbol) if MICRO["hub"] else None) or {}
        oi = [[x["t"], x["oi"]] for x in oi] if oi and isinstance(oi[0], dict) else _tolist(oi)
        ls = [[x["t"], x["buy"] / max(1e-9, 1 - x["buy"])] for x in ls] if ls and isinstance(ls[0], dict) else _tolist(ls)
        return {"symbol": symbol, "funding": f.tolist() if len(f) else [], "oi": oi, "ls_ratio": ls,
                "live": tk}
    return JSONResponse(_clean(_cached(("derivs", symbol), 60, build)))


def _tolist(a):
    return a.tolist() if isinstance(a, np.ndarray) else a


@router.get("/liqs")
def liqs(limit: int = 200):
    hub = MICRO["hub"]
    if hub is None:
        return {"rows": [], "summary": {}}
    rows = list(hub.liqs)[:limit]
    now = time.time() * 1000
    s = {}
    for r in hub.liqs:
        if now - r["t"] < 3_600_000:
            k = s.setdefault(r["symbol"], {"long_usd": 0.0, "short_usd": 0.0, "n": 0})
            k[f"{r['side']}_usd"] += r.get("notional", 0.0)
            k["n"] += 1
    return JSONResponse(_clean({"rows": rows, "summary_1h": s}))


BLOCK_USD = {"BTC": 250_000, "ETH": 150_000, "SOL": 75_000}


@router.get("/blocks")
def blocks(limit: int = 150):
    hub = MICRO["hub"]
    if hub is None:
        return {"rows": []}
    out = []
    with hub.lock:
        for (venue, coin), dq in list(hub.trades.items()):
            thr = BLOCK_USD.get(coin, 100_000)
            for t, _recv, px, q, side in list(dq)[-4000:]:
                if px * q >= thr:
                    out.append({"t": int(t), "venue": venue, "coin": coin, "px": px, "qty": q, "usd": px * q, "side": side})
    out.sort(key=lambda r: -r["t"])
    return JSONResponse(_clean({"rows": out[:limit], "thresholds": BLOCK_USD}))


@router.get("/news")
def news():
    nb = MICRO["news"]
    if nb is None:
        return {"headlines": [], "fear_greed": []}
    return JSONResponse(_clean(nb.report()))


# ------------------------------------------------------------------ universe
@router.get("/universe")
def universe():
    scan = _cached("uscan", 300, lambda: D.universe_scan(100))
    h = STATE.get("harness")
    return JSONResponse(_clean({"active": h.syms if h else D.load_universe(), "saved": D.load_universe(),
                                "candidates": scan, "rebuild": REBUILD}))


REBUILD = {"running": False, "progress": 0.0, "message": "", "symbols": None}


@router.post("/universe")
def set_universe(body: dict = Body(...)):
    syms = [s.upper() for s in body.get("symbols", []) if isinstance(s, str)]
    syms = [s if s.endswith("USDT") else s + "USDT" for s in syms][:30]
    if len(syms) < 3:
        raise HTTPException(400, "pick at least 3 symbols")
    if "BTCUSDT" not in syms:
        syms.insert(0, "BTCUSDT")
    if REBUILD["running"]:
        raise HTTPException(409, "a rebuild is already running")
    D.save_universe(syms)
    threading.Thread(target=_rebuild, args=(syms, float(body.get("days", 35))), daemon=True).start()
    return {"ok": True, "symbols": syms}


def _rebuild(syms, days):
    """Backfill a new universe in the background, then swap it in."""
    from ..harness.engine import Config, Harness
    from ..harness.live import LiveEngine
    from ..harness.store import save_state
    REBUILD.update(running=True, progress=0.0, message="downloading history", symbols=syms)
    try:
        panel, funding = {}, {}
        for k, s in enumerate(syms):
            panel[s] = D.history(s, days)
            funding[s] = D.funding_history(s, int(panel[s][0, 0]))
            REBUILD["progress"] = 0.1 * (k + 1) / len(syms)
        ts, al = D.align(panel)
        old = STATE.get("harness")
        cfg = Config(**{k: v for k, v in asdict(old.cfg).items()}) if old else Config()
        h = Harness(al, ts, cfg, funding=funding)
        REBUILD["message"] = "walk-forward backfill"
        h.backfill(lambda t, n: REBUILD.update(progress=0.1 + 0.9 * t / n))
        save_state(h)
        if STATE.get("engine"):
            STATE["engine"].stop()
        eng = LiveEngine(h)
        STATE.update(harness=h, engine=eng)
        eng.start()
        REBUILD.update(message=f"done: {len(syms)} symbols live", progress=1.0)
    except Exception as e:  # noqa: BLE001
        REBUILD["message"] = f"failed: {type(e).__name__}: {e}"
    finally:
        REBUILD["running"] = False


# ------------------------------------------------------------------ evolution, runs, config, report, ask
@router.get("/evolution")
def evolution():
    h, eng = _need()
    with eng.lock:
        return JSONResponse(_cached(("evo", h.n_processed, len(h.evo.lineage) if h.evo else 0), 300,
                                    lambda: R.evolution_report(h)))


@router.get("/runs")
def runs():
    h, eng = _need()
    with eng.lock:
        return JSONResponse(R.trades_report(h)["runs"])


@router.post("/config")
def config(body: dict = Body(...)):
    h, eng = _need()
    out = eng.control(config=body.get("config"), new_run=body.get("new_run"), auto=body.get("auto"))
    return {**out, "config": h.config_dict()}


@router.get("/report.md", response_class=PlainTextResponse)
def report_md():
    h, eng = _need()
    with eng.lock:
        return PlainTextResponse(R.markdown_report(h), headers={"Content-Disposition": "attachment; filename=tessera-report.md"})


@router.get("/ask")
def ask_ep(symbol: str):
    from ..harness.ask import ask
    h, eng = _need()
    with eng.lock:
        models = {m: h.models[m] for m in ("logit", "gbm") if m in h.models}
        if h.evo and getattr(h, "evo_models", None):
            models["evo"] = h.evo_models.get(h.evo.champion["id"])
    try:
        return JSONResponse(_clean(ask(h, symbol, {k: v for k, v in models.items() if v is not None}, eng.lock)))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except Exception as e:  # noqa: BLE001
        if "Symbol Is Invalid" in str(e):
            raise HTTPException(404, f"{symbol.upper()} is not a Bybit USDT perpetual") from None
        raise HTTPException(502, f"{type(e).__name__}: {e}") from None


# ------------------------------------------------------------------ execution venue
@router.get("/exec")
def exec_info():
    h, eng = _need()
    ex = eng.executor
    if ex is None:
        return {"available": False, "error": eng.last_error}
    return JSONResponse(_clean({"available": True, **ex.info()}))


@router.post("/exec/keys")
def exec_keys(body: dict = Body(...)):
    """Store demo/testnet keys in data/.env (0600). Keys are never returned, only their last 4 chars."""
    from ..broker.bybit import ALLOWED, BybitClient, save_env
    venue = body.get("venue", "demo")
    if venue not in ALLOWED:
        raise HTTPException(400, "venue must be demo or testnet")
    key, secret = (body.get("key") or "").strip(), (body.get("secret") or "").strip()
    upd = {"TESSERA_VENUE": venue}
    if key and secret:
        upd[f"BYBIT_{venue.upper()}_KEY"] = key
        upd[f"BYBIT_{venue.upper()}_SECRET"] = secret
    save_env(upd)
    h, eng = _need()
    if eng.executor:
        eng.executor.auto = False
        eng.executor.client = BybitClient(venue)
        eng.executor.venue = venue
        eng.executor.refresh()
    return exec_info()


@router.post("/exec/test")
def exec_test():
    h, eng = _need()
    if not eng.executor:
        raise HTTPException(503, "executor unavailable")
    acc = eng.executor.refresh()
    return JSONResponse(_clean(acc))


# ------------------------------------------------------------------ lab, execution desk, arena, native core
_jobs: dict = {}


def _bg(key, ttl, fn):
    """Run slow research jobs in the background; poll returns {'status': 'running'} until done."""
    now = time.time()
    j = _jobs.get(key)
    if j and (j["status"] == "running" or now - j["t"] < ttl):
        return j
    j = {"status": "running", "t": now}
    _jobs[key] = j

    def work():
        try:
            j["result"] = fn()
            j["status"] = "done"
        except Exception as e:  # noqa: BLE001
            j["status"] = "error"
            j["error"] = f"{type(e).__name__}: {e}"
        j["t"] = time.time()
    threading.Thread(target=work, daemon=True).start()
    return j


@router.get("/lab/families")
def lab_families():
    from ..lab.backtest import FAMILIES
    return FAMILIES


@router.post("/lab/run")
def lab_run(body: dict = Body(...)):
    from ..lab.backtest import run
    args = {"symbol": str(body.get("symbol", "BTCUSDT")).upper(), "interval": str(body.get("interval", "60")),
            "days": float(body.get("days", 365)), "family": body.get("family", "momentum"),
            "fee_bps": float(body.get("fee_bps", 5.5)), "csv": body.get("csv") or None}
    if args["interval"] not in ("5", "15", "60", "240", "D"):
        raise HTTPException(400, "interval must be 5, 15, 60, 240 or D")
    key = ("lab", tuple((k, v if k != "csv" else hash(v)) for k, v in args.items()))
    return JSONResponse(_clean(_bg(key, 600, lambda: run(**args))))


@router.get("/exec/sor")
def exec_sor(coin: str = "BTC", side: int = 1, usd: float = 1_000_000):
    from ..lab.execution import sor
    return JSONResponse(_clean(_cached(("sor", coin, side, usd), 3, lambda: sor(coin, 1 if side > 0 else -1, usd))))


@router.get("/exec/ac")
def exec_ac(coin: str = "BTC", usd: float = 5_000_000, minutes: float = 30, slices: int = 30):
    from ..lab.execution import almgren_chriss
    kyle = None
    me = MICRO["engine"]
    if me is not None and coin in me.coins:
        try:
            k_ = me.flow(coin).get("kyle_lambda_bps_per_musd")
            kyle = k_ if k_ and k_ > 0 else None
        except Exception:  # noqa: BLE001
            kyle = None
    return JSONResponse(_clean(_cached(("ac", coin, usd, minutes, slices), 10,
                                       lambda: almgren_chriss(coin, usd, minutes, int(slices), kyle))))


@router.get("/arena/weather")
def arena_weather():
    from ..arena.scoring import weather
    return JSONResponse(_clean(_bg("weather", 3600, lambda: weather(60))))


@router.get("/arena/markets")
def arena_markets():
    from ..arena.scoring import manifold
    return JSONResponse(_clean(_bg("manifold", 3600, lambda: manifold(150, 7))))


@router.get("/native/bench")
def native_bench():
    from ..native import benchmark
    return JSONResponse(_clean(_bg("native", 86400, lambda: benchmark(300_000))))


# ------------------------------------------------------------------ verifiable ledger
@router.get("/ledger")
def ledger_status():
    from ..harness.ledger import Ledger
    eng = STATE.get("engine")
    lg = eng.ledger if eng is not None and hasattr(eng, "ledger") else Ledger()
    return _clean({**lg.status(), "recent": lg.recent(12)})


@router.post("/ledger/verify")
def ledger_verify():
    from ..harness.ledger import PATH, verify
    eng = STATE.get("engine")
    if eng is not None and hasattr(eng, "ledger"):
        with eng.ledger.lock:
            return verify(PATH)
    return verify(PATH)


@router.get("/ledger/download")
def ledger_download():
    from fastapi.responses import FileResponse
    from ..harness.ledger import PATH
    if not os.path.exists(PATH):
        raise HTTPException(404, "no ledger yet: it starts with the first live bar")
    return FileResponse(PATH, media_type="application/x-ndjson", filename="tessera-ledger.jsonl")


# ------------------------------------------------------------------ alerts
def start_alerts() -> None:
    from .. import alerts
    alerts.start(lambda: STATE.get("harness"), lambda: STATE.get("engine"))


@router.get("/alerts")
def alerts_get(request: Request, since: int = 0):
    from ..alerts import ALERTS
    r = ALERTS.report(since)
    u = request.scope.get("state", {}).get("user")
    if not u or u.get("role") != "admin":            # delivery settings and push log are admin-only
        r["config"], r["push_log"] = None, []
    return r


# ------------------------------------------------------------------ history + audit (database)
@router.get("/history")
def history(symbol: str | None = None, days: float | None = None, fmt: str = "json", limit: int = 5000):
    from .. import db
    t0 = int((time.time() - days * 86400) * 1000) if days else None
    rows = db.query_trades(symbol, t0, None, max(1, min(50_000, limit)))
    if fmt == "csv":
        import csv
        import io
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["key"])
        w.writeheader(); w.writerows(rows)
        return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=tessera-trades.csv"})
    return {"n": len(rows), "trades": rows}


@router.get("/audit")
def audit_log(limit: int = 200):
    from .. import db
    return {"rows": db.audit_rows(max(1, min(2000, limit)))}


@router.post("/alerts/config")
def alerts_config(body: dict = Body(...)):
    from ..alerts import Alerts
    try:
        return Alerts.set_config(body)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/alerts/test")
def alerts_test():
    from ..alerts import ALERTS
    return {"results": ALERTS.test()}


# ------------------------------------------------------------------ portfolio risk
@router.get("/risk")
def risk(days: int = 7):
    """Correlation of hourly returns, the open book's exposure, beta to BTC and VaR (parametric + historical)."""
    h, eng = _need()
    lock = eng.lock if eng else threading.RLock()
    with lock:
        syms = list(h.syms)
        n = min(len(h.ts), days * 288 + 1)
        closes = np.array([h.bars[s][-n:, 4] for s in syms], float)
        pos = [{"symbol": p.symbol, "side": p.side, "qty": p.qty, "entry": p.entry, "risk": p.risk, "mode": p.mode}
               for p in h.positions.values()]
        quotes = dict(eng.quotes) if eng else {}
        equity = h._equity(len(h.ts) - 1)
    hourly = closes[:, ::-1][:, ::12][:, ::-1]               # sample every 12th 5m close, anchored at the latest bar
    r = np.diff(np.log(hourly), axis=1)
    ok = np.isfinite(r).all(axis=0)
    r = r[:, ok]
    corr = np.corrcoef(r) if r.shape[1] > 3 else np.eye(len(syms))
    cov = np.cov(r) if r.shape[1] > 3 else np.zeros((len(syms), len(syms)))
    vol = np.sqrt(np.diag(cov) * 24 * 365)
    bi = syms.index("BTCUSDT") if "BTCUSDT" in syms else 0
    beta = cov[:, bi] / cov[bi, bi] if cov[bi, bi] > 0 else np.zeros(len(syms))
    w = np.zeros(len(syms))
    for p in pos:
        px = (quotes.get(p["symbol"]) or {}).get("last") or p["entry"]
        p["notional"] = p["side"] * p["qty"] * px
        w[syms.index(p["symbol"])] += p["notional"]
    sd_h = float(np.sqrt(w @ cov @ w)) if w.any() else 0.0
    hist = (w @ (np.exp(r) - 1)) if w.any() else np.zeros(r.shape[1])
    return _clean({
        "symbols": syms, "corr": corr.round(3).tolist(), "vol_ann": vol.round(4).tolist(), "beta_btc": beta.round(3).tolist(),
        "n_hours": int(r.shape[1]), "days": days, "positions": pos, "equity": equity,
        "gross": float(np.abs(w).sum()), "net": float(w.sum()), "beta_net": float((w * beta).sum()),
        "var95_1h": 1.645 * sd_h, "var95_1d": 1.645 * sd_h * np.sqrt(24),
        "hist_worst_1h": float(hist.min()) if w.any() else 0.0,
        "avg_corr": float((corr.sum() - len(syms)) / max(1, len(syms) * (len(syms) - 1))),
    })


# ------------------------------------------------------------------ options & volatility desk
@router.get("/options")
def options(coin: str = "BTC", exp: int = 0, level: float = 0.0):
    """Live implied-vol surface (SVI per expiry), arbitrage checks, risk-neutral density and chain."""
    from fastapi import HTTPException
    from .. import options as O
    coin = coin.upper() if coin.upper() in ("BTC", "ETH") else "BTC"
    try:
        rv = _cached(("rv", coin), 600, lambda: O.realized(coin))
        surf = _cached(("opt", coin), 20, lambda: O.surface(coin, rv=rv))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"options data unavailable: {e}") from e
    fitted = [s for s in surf["slices"] if "svi" in s]
    if not fitted:
        raise HTTPException(503, "no expiry had enough two-sided quotes to fit a smile")
    sel = next((s for s in fitted if s["exp"] == exp), None) or next((s for s in fitted if s["days"] >= 7), fitted[-1])
    sm = _cached(("smile", coin, sel["exp"], surf["t"]), 20, lambda: O.smile(surf, sel["exp"]))
    lvl = level if level > 0 else round(sel["F"] * 1.1, -2)
    out = {k: v for k, v in surf.items() if not k.startswith("_")}
    out.update({"exp": sel["exp"], "smile": {k: v for k, v in sm.items() if not k.startswith("_")},
                "level": lvl, "p_above": O.prob_above(sm, lvl), "p_below": 1 - (O.prob_above(sm, lvl) or 0),
                "chain": O.chain_table(surf, sel["exp"])})
    return JSONResponse(_clean(out))


# ------------------------------------------------------------------ pre-trade risk gateway
def _gate():
    from fastapi import HTTPException
    eng = STATE.get("engine")
    if eng is None or not hasattr(eng, "gate"):
        raise HTTPException(503, "the live engine is not running")
    return eng


@router.get("/gateway")
def gateway_status():
    eng = _gate()
    return JSONResponse(_clean(eng.gate.status()))


@router.post("/gateway")
def gateway_limits(body: dict = Body(...)):
    from fastapi import HTTPException
    eng = _gate()
    try:
        eng.gate.update(body)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e
    with eng.lock:
        eng.h.log("warn", "Risk gateway limits changed: " + ", ".join(f"{k}={v}" for k, v in body.items()), int(time.time() * 1000))
    return JSONResponse(_clean(eng.gate.status()))


@router.post("/gateway/test")
def gateway_test(body: dict = Body(...)):
    """Dry-run a hypothetical order through every check. Nothing is sent or counted."""
    from fastapi import HTTPException
    eng = _gate()
    sym = str(body.get("symbol", "BTCUSDT")).upper()
    side = 1 if float(body.get("side", 1)) > 0 else -1
    usd = float(body.get("usd", 5_000))
    off = float(body.get("offset_bps", 0))
    with eng.lock:
        q = eng.quotes.get(sym)
        mid = (q["bid"] + q["ask"]) / 2 if q and q.get("bid") and q.get("ask") else None
        if not mid:
            raise HTTPException(400, f"no live quote for {sym}")
        px = mid * (1 + side * off / 1e4)
        return JSONResponse(_clean(eng.gate.check({"symbol": sym, "side": side, "qty": usd / px, "price": px},
                                                  eng._gate_ctx(sym), dry_run=True)))
