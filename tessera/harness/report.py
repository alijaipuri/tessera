"""JSON reports for the terminal and a Markdown export: evaluation, validation, trades,
evolution, forecast cards. Every skill number uses independent windows only."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict

import numpy as np

from . import metrics as M
from .events import EVENT_LABEL, EVENTS, REGIMES
from .quant import CLASS_NAMES, EVENT, H, K, K_STOP, QUESTIONS, Q_LABEL, RR, STOP, TARGET, TIME, ev_r


def _f(x, d=4):
    """Round for JSON: d decimals, but keep 4 significant figures for small magnitudes (λ = 1e-6 must not become 0)."""
    if x is None or not np.isfinite(x):
        return None
    x = float(x)
    return float(f"{x:.4g}") if x != 0 and abs(x) < 10 ** (1 - d) else round(x, d)


def _clean(v):
    if isinstance(v, (float, np.floating)):
        return _f(float(v))
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    return v


def _pooled(h, model: str, q: str, t_upto: int | None = None, run: int | None = None):
    """Independent, matured OOS windows pooled over symbols."""
    t_upto = h.n_processed if t_upto is None else t_upto
    mask = h._indep_mask(t_upto)
    if run is not None:
        mask &= h.run_of == run
    out = {"C": [], "P": [], "B": [], "y": [], "sym": [], "t": []}
    for i, s in enumerate(h.syms):
        C, y = h.C[model][q][i], h.Y[s][q]
        ok = mask & np.isfinite(C[:, 0]) & np.isfinite(y)
        idx = np.nonzero(ok)[0]
        out["C"].append(C[idx]); out["P"].append(h.P[model][q][i][idx]); out["B"].append(h.B[q][i][idx])
        out["y"].append(y[idx]); out["sym"].append(np.full(len(idx), i)); out["t"].append(idx)
    return {k: (np.vstack(v) if k in ("C", "P", "B") else np.concatenate(v)) for k, v in out.items()}


def _ll(P, y):
    return float(-np.mean(np.log(np.clip(P[np.arange(len(y)), y], 1e-6, 1))))


def _brier(P, y):
    O = np.zeros_like(P)
    O[np.arange(len(y)), y] = 1
    return float(np.mean(np.sum((P - O) ** 2, 1)))


def _rps(P, y):
    return M.rps(P, y) if P.shape[1] > 2 else _brier(P, y) / 2


# ------------------------------------------------------------------ realised outcomes
def realised_r(h, s: str, side: int, gross: bool = False) -> np.ndarray:
    """Realised R of the bracket at every bar (target RR, stop -1, time-out marked at t+H), after costs
    unless gross=True."""
    q = "long" if side > 0 else "short"
    y = h.Y[s][q]
    c = h.bars[s][:, 4]
    sf = K_STOP * h.sigma[s] * math.sqrt(H)
    out = np.full(len(y), np.nan)
    m = len(y) - H
    tr = side * (c[H:] / c[:m] - 1) / np.maximum(sf[:m], 1e-12)
    r = np.where(y[:m] == TARGET, RR, np.where(y[:m] == STOP, -1.0, np.clip(tr, -1, RR)))
    if not gross:
        cfg = h.cfg
        c_entry = cfg.taker_fee + cfg.slippage
        cost = np.where(y[:m] == TARGET, c_entry + cfg.maker_fee,
                        np.where(y[:m] == STOP, c_entry + cfg.taker_fee + cfg.slippage, c_entry + cfg.taker_fee + cfg.slippage / 2))
        r = r - cost / np.maximum(sf[:m], 1e-12)
    out[:m] = r
    return out


def cost_r(h, s: str) -> np.ndarray:
    """Average round-trip cost in R at each bar (entry + typical exit)."""
    cfg = h.cfg
    sf = K_STOP * h.sigma[s] * math.sqrt(H)
    return (2 * cfg.taker_fee + 1.5 * cfg.slippage) / np.maximum(sf, 1e-12)


# ------------------------------------------------------------------ evaluation
def eval_report(h, model: str, run: int | None = None) -> dict:
    qs = {}
    for q in QUESTIONS:
        d = _pooled(h, model, q, run=run)
        y = d["y"].astype(int)
        n = len(y)
        if n < 10:
            qs[q] = {"n": n, "label": Q_LABEL[q]}
            continue
        C, P, B = d["C"].astype(float), d["P"].astype(float), d["B"].astype(float)
        clim = np.bincount(y, minlength=K[q]) / n
        CL = np.tile(clim, (n, 1))
        UN = np.full((n, K[q]), 1.0 / K[q])
        r = {"n": n, "label": Q_LABEL[q], "classes": CLASS_NAMES[q], "k": K[q], "weight": h.weights[model][q]}
        for name, X in (("cal", C), ("raw", P), ("base", B)):
            r[f"ll_{name}"] = _ll(X, y)
            r[f"brier_{name}"] = _brier(X, y)
            r[f"rps_{name}"] = _rps(X, y)
        r["ll_clim"], r["brier_clim"], r["rps_clim"] = _ll(CL, y), _brier(CL, y), _rps(CL, y)
        r["ll_uniform"], r["brier_uniform"], r["rps_uniform"] = _ll(UN, y), _brier(UN, y), _rps(UN, y)
        # best blend in hindsight (upper bound on what calibration could do)
        best = min((_ll(w * P + (1 - w) * B, y), w) for w in np.linspace(0, 1, 21))
        r["ll_best_blend"], r["best_blend_w"] = best
        r["skill_base"] = M.skill(r["rps_cal"], r["rps_base"])
        r["skill_raw_base"] = M.skill(r["rps_raw"], r["rps_base"])
        r["skill_clim"] = M.skill(r["rps_cal"], r["rps_clim"])
        r["skill_uniform"] = M.skill(r["rps_cal"], r["rps_uniform"])
        sk, lo, hi = M.bootstrap_skill(C, B, y, cat=True)
        r["skill_ci"] = [lo, hi]
        r["verdict"] = "skill" if lo > 0 else "no skill" if hi < 0 else "undecided"
        r["accuracy"], r["majority"] = float(np.mean(C.argmax(1) == y)), float(clim.max())
        ev = EVENT[q]
        if ev is not None:
            ye = (y == ev).astype(float)
            r["event"] = CLASS_NAMES[q][ev]
            r["auc"] = M.auc(C[:, ev], ye)
            r["auc_base"] = M.auc(B[:, ev], ye)
            r["rel_cal"], r["ece_cal"] = M.reliability(C[:, ev], ye)
            r["rel_raw"], r["ece_raw"] = M.reliability(P[:, ev], ye)
            r["rel_base"], r["ece_base"] = M.reliability(B[:, ev], ye)
            r["base_rate"] = float(ye.mean())
        if q == "dist":
            r["pit"] = M.pit_hist(C, y)
            r["pit_base"] = M.pit_hist(B, y)
        days = (h.ts[d["t"]] // 86_400_000).astype(np.int64)
        folds = []
        for dd in np.unique(days):
            m = days == dd
            if m.sum() >= 20:
                folds.append({"day": int(dd) * 86_400_000, "n": int(m.sum()),
                              "skill": M.skill(_rps(C[m], y[m]), _rps(B[m], y[m]))})
        r["folds"] = folds
        qs[q] = _clean(r)
    gaps = h.gap.get(model)
    probe = float(np.nanmean(gaps)) if gaps is not None and np.isfinite(gaps).any() else None
    return {"model": model, "questions": qs, "probes": probes(h, model), "mirror_gap": probe,
            "weights_hist": _clean(h.weight_hist[-60:]),
            "ev_ranking": ev_ranking(h, model), "baselines": baselines(h, model), "horizon_bars": H, "rr": RR,
            "k_stop": K_STOP, "run": run}


def probes(h, model: str) -> dict:
    """Consistency probes. Brackets are nested, so P(long target) ≤ P(short stop) and
    P(short target) ≤ P(long stop) must hold for any coherent forecaster."""
    t1 = h.n_processed + 1
    Cl, Cs, Cd = h.C[model]["long"][:, :t1], h.C[model]["short"][:, :t1], h.C[model]["dir"][:, :t1]
    ok = np.isfinite(Cl[..., 0]) & np.isfinite(Cs[..., 0])
    eps = 0.01
    v1 = (Cl[..., TARGET] > Cs[..., STOP] + eps) & ok
    v2 = (Cs[..., TARGET] > Cl[..., STOP] + eps) & ok
    lean = (Cl[..., TARGET] - Cl[..., STOP]) - (Cs[..., TARGET] - Cs[..., STOP])
    dirl = Cd[..., 1] - 0.5
    agree = np.sign(lean[ok]) == np.sign(dirl[ok])
    out = {"n": int(ok.sum()), "nested_violation_rate": float((v1 | v2).sum() / max(ok.sum(), 1)),
           "dir_bracket_agreement": float(agree.mean()) if ok.any() else None}
    g = h.gap.get(model)
    if g is not None and np.isfinite(g).any():
        out["mirror_gap_mean"] = float(np.nanmean(g)); out["mirror_gap_p95"] = float(np.nanpercentile(g, 95))
    out["repeat_determinism"] = 1.0          # local models are deterministic; checked live by ASK (repeat probe)
    return out


def ev_ranking(h, model: str) -> dict:
    """Does a higher predicted EV come with a higher realised R? (independent windows, after costs)"""
    mask = h._indep_mask(h.n_processed)
    cfg = h.cfg
    evs, rs = [], []
    for i, s in enumerate(h.syms):
        sf = K_STOP * h.sigma[s] * math.sqrt(H)
        for side, q in ((1, "long"), (-1, "short")):
            C = h.C[model][q][i]
            rr = realised_r(h, s, side)
            ok = mask & np.isfinite(C[:, 0]) & np.isfinite(rr) & np.isfinite(sf)
            idx = np.nonzero(ok)[0]
            ev = np.array([ev_r(C[t], sf[t], cfg.taker_fee, cfg.maker_fee, cfg.slippage) for t in idx])
            evs.append(ev); rs.append(rr[idx])
    ev, rr = np.concatenate(evs), np.concatenate(rs)
    if len(ev) < 50:
        return {"n": int(len(ev))}
    qs = np.quantile(ev, np.linspace(0, 1, 11))
    k = np.clip(np.searchsorted(qs, ev, side="right") - 1, 0, 9)
    buckets = [{"ev": float(ev[k == b].mean()), "realised": float(rr[k == b].mean()), "n": int((k == b).sum())}
               for b in range(10) if (k == b).any()]
    pos = ev > cfg.min_edge_r
    return _clean({"n": int(len(ev)), "spearman": M.spearman(ev, rr), "buckets": buckets,
                   "above_threshold": {"n": int(pos.sum()), "realised_r": float(rr[pos].mean()) if pos.any() else None},
                   "note": "realised R after the same costs as the EV"})


def baselines(h, model: str) -> dict:
    """Realised R per independent window: always long, always short, the model's preferred side,
    and the base-rate-only policy (EV from base rates instead of the model)."""
    mask = h._indep_mask(h.n_processed)
    cfg = h.cfg
    out = {"always_long": [], "always_short": [], "model_side": [], "model_side_gross": [], "cost_r": [],
           "base_policy": []}
    per_sym = []
    for i, s in enumerate(h.syms):
        rl, rs = realised_r(h, s, 1), realised_r(h, s, -1)
        gl, gs = realised_r(h, s, 1, gross=True), realised_r(h, s, -1, gross=True)
        sf = K_STOP * h.sigma[s] * math.sqrt(H)
        Cl, Cs = h.C[model]["long"][i], h.C[model]["short"][i]
        ok = mask & np.isfinite(rl) & np.isfinite(Cl[:, 0])
        idx = np.nonzero(ok)[0]
        if not len(idx):
            continue
        evl = np.array([ev_r(Cl[t], sf[t], cfg.taker_fee, cfg.maker_fee, cfg.slippage) for t in idx])
        evs = np.array([ev_r(Cs[t], sf[t], cfg.taker_fee, cfg.maker_fee, cfg.slippage) for t in idx])
        side_long = evl >= evs
        ms = np.where(side_long, rl[idx], rs[idx])
        mg = np.where(side_long, gl[idx], gs[idx])
        Bl, Bs = h.B["long"][i], h.B["short"][i]
        bl = np.array([ev_r(Bl[t], sf[t], cfg.taker_fee, cfg.maker_fee, cfg.slippage) for t in idx])
        bs_ = np.array([ev_r(Bs[t], sf[t], cfg.taker_fee, cfg.maker_fee, cfg.slippage) for t in idx])
        bpol = np.where((bl >= cfg.min_edge_r) & (bl >= bs_), rl[idx], np.where(bs_ >= cfg.min_edge_r, rs[idx], np.nan))
        out["always_long"].append(rl[idx]); out["always_short"].append(rs[idx]); out["model_side"].append(ms)
        out["model_side_gross"].append(mg); out["cost_r"].append(cost_r(h, s)[idx]); out["base_policy"].append(bpol)
        stop_bps = float(np.nanmean(sf[idx]) * 1e4)
        g = float(np.mean(mg))
        per_sym.append({"symbol": s, "n": int(len(idx)), "gross_r": g, "cost_r": float(np.mean(cost_r(h, s)[idx])),
                        "net_r": float(np.mean(ms)), "stop_bps": stop_bps,
                        "gross_bps": g * stop_bps, "breakeven_cost_bps": max(0.0, g * stop_bps)})
    agg = {}
    for k, v in out.items():
        a = np.concatenate(v) if v else np.array([])
        a = a[np.isfinite(a)]
        agg[k] = {"mean": float(a.mean()) if len(a) else None, "n": int(len(a))}
    g = agg["model_side_gross"]["mean"]
    return _clean({"summary": agg, "per_symbol": per_sym,
                   "edge_vs_cost": {"gross_r": g, "cost_r": agg["cost_r"]["mean"], "net_r": agg["model_side"]["mean"]}})


# ------------------------------------------------------------------ validation
def _skill_ci(C, B, y, n_boot=200):
    s_, lo, hi = M.bootstrap_skill(C, B, y, n_boot=n_boot, cat=True)
    return {"skill": _f(s_), "lo": _f(lo), "hi": _f(hi), "n": int(len(y)),
            "verdict": "skill" if lo > 0 else "no skill" if hi < 0 else "undecided"}


def valid_report(h) -> dict:
    m = h.cfg.primary
    syms = []
    for s in h.syms:
        v = h.valid_stats.get(s, {})
        syms.append({"symbol": s, "validated": h.validated[s], **_clean(v)})
    rows = {"C": [], "B": [], "y": [], "t": [], "sym": [], "q": []}
    for q in ("long", "short"):
        d = _pooled(h, m, q)
        for k in ("C", "B", "y", "t", "sym"):
            rows[k].append(d[k])
        rows["q"].append(np.full(len(d["y"]), 1 if q == "long" else -1))
    C, B = np.vstack(rows["C"]).astype(float), np.vstack(rows["B"]).astype(float)
    y, t, si = np.concatenate(rows["y"]).astype(int), np.concatenate(rows["t"]), np.concatenate(rows["sym"])
    side = np.concatenate(rows["q"])
    rr = np.array([realised_r(h, h.syms[a], sd)[b] for a, b, sd in zip(si, t, side)])
    pref = np.array([1 if h.ev[a, b, 0] >= h.ev[a, b, 1] else -1 for a, b in zip(si, t)])

    def sk(mask):
        if mask.sum() < 20:
            return {"n": int(mask.sum())}
        o = _skill_ci(C[mask], B[mask], y[mask])
        pm = mask & (side == pref)
        o["pref_r"] = _f(float(np.nanmean(rr[pm]))) if pm.any() else None
        return o

    hour = ((h.ts[t] // 3_600_000) % 24).astype(int)
    by_hour = [{"hour": hh, **sk(hour == hh)} for hh in range(24)]
    reg = np.array([h.REG[h.syms[a]][b] for a, b in zip(si, t)])
    regimes = [{"regime": REGIMES[k], **sk(reg == k)} for k in range(len(REGIMES))]
    session = [{"session": name, **sk((hour >= a) & (hour < b))}
               for name, (a, b) in (("Asia 00-08", (0, 8)), ("Europe 08-13", (8, 13)), ("US 13-21", (13, 21)), ("Late 21-24", (21, 24)))]
    evm = np.array([h.EV[h.syms[a]][b] != 0 for a, b in zip(si, t)])
    by_event = [{"event": EVENT_LABEL[e], **sk(evm[:, k])} for k, e in enumerate(EVENTS)]
    by_event.append({"event": EVENT_LABEL["none"], **sk(~evm.any(1))})
    # walk-forward folds with a base-rate-only control (policy trades from base rates alone)
    tr = [x for x in h.trades]
    folds = []
    days = (h.ts[t] // 86_400_000).astype(np.int64)
    for dd in np.unique(days):
        mk = days == dd
        if mk.sum() < 20:
            continue
        f = sk(mk)
        day_tr = [x for x in tr if x.t_entry // 86_400_000 == dd]
        f.update({"day": int(dd) * 86_400_000, "trades": len(day_tr), "pnl": _f(sum(x.pnl for x in day_tr), 2)})
        folds.append(f)
    bl = baselines(h, m)
    ph = h.ph_series[-2000:]
    return _clean({"primary": m, "symbols": syms, "by_hour": by_hour, "regimes": regimes, "sessions": session,
                   "events": by_event, "folds": folds, "edge_vs_cost": bl["per_symbol"],
                   "edge_summary": bl["edge_vs_cost"], "base_policy": bl["summary"]["base_policy"],
                   "drift": {"series": [[a, _f(b), _f(c)] for a, b, c in ph], "lambda": h.cfg.ph_lambda,
                             "alarm": h.drift_paused, "action": h.cfg.drift_action},
                   "train_log": h.train_log[-30:], "min_windows": h.cfg.min_windows,
                   "weights": h.weights, "weights_hist": h.weight_hist[-40:],
                   "execution": execution_quality(h)})


def execution_quality(h) -> dict:
    tr = h.trades
    if not tr:
        return {"n": 0, "missed": len(h.missed)}
    mk = {5: [], 15: [], 60: []}
    for x in tr:
        b = h.bars[x.symbol]
        i = x.i_entry
        for mins in mk:
            j = i + mins // 5
            if j < len(b):
                mk[mins].append(x.side * (b[j, 4] / x.entry - 1) * 1e4)
    missed_r = []
    for m in h.missed:
        i = m.get("i")
        if i is not None and 0 <= i < len(h.ts):
            v = realised_r(h, m["symbol"], m["side"])[i]
            if np.isfinite(v):
                missed_r.append(v)
    return _clean({
        "n": len(tr), "is_bps_mean": float(np.mean([x.is_bps for x in tr])),
        "is_bps_p90": float(np.percentile([x.is_bps for x in tr], 90)),
        "entry_slip_bps": float(np.mean([x.slippage_bps for x in tr])),
        "fees": float(sum(x.fees for x in tr)), "funding": float(sum(x.funding for x in tr)),
        "markouts_bps": {f"{k}m": (float(np.mean(v)) if v else None) for k, v in mk.items()},
        "maker_share": float(np.mean([x.entry_mode == "maker" for x in tr])),
        "missed": len(h.missed), "missed_hypothetical_r": float(np.mean(missed_r)) if missed_r else None,
        "missed_reasons": dict(Counter(m["why"] for m in h.missed)),
        "mfe_r": float(np.mean([x.mfe_r for x in tr])), "mae_r": float(np.mean([x.mae_r for x in tr])),
    })


# ------------------------------------------------------------------ trades & runs
def _trade_stats(tr, eq0):
    pnl = [t["pnl"] for t in tr]
    wins = [p for p in pnl if p > 0]
    losses = [p for p in pnl if p <= 0]
    return {"trades": len(tr), "net_pnl": _f(sum(pnl), 2), "fees": _f(sum(t["fees"] for t in tr), 2),
            "funding": _f(sum(t.get("funding", 0) for t in tr), 2),
            "win_rate": _f(len(wins) / len(tr)) if tr else None,
            "profit_factor": _f(sum(wins) / abs(sum(losses))) if losses and sum(losses) else None,
            "avg_r": _f(np.mean([t["r"] for t in tr])) if tr else None,
            "return_pct": _f(sum(pnl) / eq0 * 100, 3) if eq0 else None}


def trades_report(h) -> dict:
    tr = [asdict(t) for t in h.trades]
    eq = h.equity_curve
    peak, dd = -1e18, 0.0
    for _, e, _c in eq:
        peak = max(peak, e)
        dd = max(dd, peak - e)
    stats = {**_trade_stats(tr, h.cfg.equity0), "max_drawdown": _f(dd, 2),
             "equity": _f(eq[-1][1], 2) if eq else h.cfg.equity0,
             "strict": sum(1 for t in tr if t["mode"] == "strict"), "explore": sum(1 for t in tr if t["mode"] == "explore"),
             "avg_slippage_bps": _f(np.mean([t["slippage_bps"] for t in tr]), 2) if tr else None,
             "exit_reasons": dict(Counter(t["reason"] for t in tr)),
             "ev_vs_r_spearman": _f(M.spearman([t["ev"] for t in tr], [t["r"] for t in tr])) if len(tr) >= 5 else None}
    runs = []
    for r in h.runs:
        rt = [t for t in tr if t["run"] == r["id"]]
        dec = int((h.decision[:, h.run_of == r["id"]] != 0).sum())
        nb = int((h.run_of == r["id"]).sum())
        runs.append({"id": r["id"], "label": r["label"], "t_start": r["t_start"], "bars": nb,
                     "decisions": nb * len(h.syms), "signals": dec, **_trade_stats(rt, r["equity_start"]),
                     "mode": r["config"]["mode"], "primary": r["config"]["primary"]})
    runs.append({"id": "all", "label": "Overall", "bars": int(h.n_processed + 1), **_trade_stats(tr, h.cfg.equity0)})
    step = max(1, len(eq) // 800)
    return {"stats": stats, "runs": _clean(runs), "trades": _clean(tr[-500:][::-1]),
            "equity": [[a, _f(b, 2)] for a, b, _ in eq[::step]] + ([[eq[-1][0], _f(eq[-1][1], 2)]] if eq else []),
            "r_values": [_f(t["r"], 3) for t in tr], "missed": _clean(h.missed[-100:][::-1])}


# ------------------------------------------------------------------ evolution
def evolution_report(h) -> dict:
    if not h.evo:
        return {"enabled": False}
    e = h.evo
    lin = []
    for x in e.lineage:
        y = dict(x)
        if y.get("t") is not None:
            y["t_ms"] = int(h.ts[min(y["t"], len(h.ts) - 1)])
        lin.append(y)
    # rolling total log-loss of every model ever run, on independent windows (lower is better)
    mask = h._indep_mask(h.n_processed)
    days = (h.ts // 86_400_000).astype(np.int64)
    curves = {}
    for pid, preds in e.preds.items():
        pts = []
        for dd in np.unique(days[mask]):
            sel = mask & (days == dd)
            tot, n = 0.0, 0
            for i, s in enumerate(h.syms):
                idx = np.nonzero(sel & np.isfinite(preds["long"][i, :, 0]))[0]
                for q in QUESTIONS:
                    y = h.Y[s][q][idx]
                    ok = np.isfinite(y)
                    if ok.sum():
                        P = preds[q][i, idx[ok]]
                        tot += float(-np.log(np.clip(P[np.arange(ok.sum()), y[ok].astype(int)], 1e-6, 1)).sum())
                        n += int(ok.sum())
            if n:
                pts.append([int(dd) * 86_400_000, tot / n])
        curves[pid] = pts
    return _clean({"enabled": True, **{k: v for k, v in e.state().items() if k != "lineage"}, "lineage": lin,
                   "curves": curves, "importance": h.importance_hist[-12:]})


# ------------------------------------------------------------------ cards & markers
def forecast_card(h, s: str, t: int | None = None) -> dict:
    i = h.syms.index(s)
    t = h.n_processed if t is None else t
    m = h.cfg.primary
    price = float(h.bars[s][t, 4])
    sig = float(h.sigma[s][t])
    stop = K_STOP * sig * math.sqrt(H) * price
    evs = [EVENT_LABEL[EVENTS[k]] for k in range(len(EVENTS)) if h.EV[s][t, k] != 0]
    rg = h.REG[s][t]
    card = {"symbol": s, "t": int(h.ts[t]), "price": price, "sigma_bar": _f(sig, 6), "stop_dist": _f(stop, 8),
            "levels": {"long": {"stop": price - stop, "target": price + RR * stop},
                       "short": {"stop": price + stop, "target": price - RR * stop}},
            "primary": m, "models": {}, "validated": h.validated[s], "valid": _clean(h.valid_stats.get(s, {})),
            "decision": int(h.decision[i, t]), "reason": h.reason.get((i, t)), "ev": [_f(x, 3) for x in h.ev[i, t]],
            "mode": h.cfg.mode, "drift_paused": h.drift_paused, "killed": h.killed,
            "events": evs, "regime": REGIMES[rg] if rg >= 0 else None,
            "funding_bp": _f(float(h.X[s][t, 21]), 3) if h.X[s].shape[1] > 21 else None,
            "evo_champion": h.evo.champion["label"] if h.evo else None}
    for mm in h.cfg.models:
        card["models"][mm] = {q: {"raw": _clean(h.P[mm][q][i, t].astype(float).tolist()),
                                  "cal": _clean(h.C[mm][q][i, t].astype(float).tolist()),
                                  "w": h.weights[mm][q]} for q in QUESTIONS}
    card["base"] = {q: _clean(h.B[q][i, t].astype(float).tolist()) for q in QUESTIONS}
    card["classes"] = CLASS_NAMES
    card["labels"] = Q_LABEL
    return card


def markers(h, s: str, lookback_bars: int = 2000) -> dict:
    i = h.syms.index(s)
    n = h.n_processed + 1
    a = max(0, n - lookback_bars)
    dec = [{"t": int(h.ts[t]), "side": int(np.sign(h.decision[i, t])), "explore": abs(int(h.decision[i, t])) == 2,
            "ev": _f(float(np.nanmax(h.ev[i, t])), 3)} for t in range(a, n) if h.decision[i, t] != 0]
    trs = [asdict(t) for t in h.trades if t.symbol == s and t.t_entry >= int(h.ts[a])]
    pos = h.positions.get(s)
    return {"decisions": dec, "trades": _clean(trs), "position": _clean(asdict(pos)) if pos else None}


# ------------------------------------------------------------------ markdown export
def markdown_report(h) -> str:
    L = []
    w = L.append
    t0, t1 = int(h.ts[h.cfg.warmup_days * 288]), int(h.ts[h.n_processed])
    import datetime as dt
    f = lambda ms: dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")  # noqa: E731
    w("# Tessera forecast harness: report\n")
    w(f"Out-of-sample period: {f(t0)} → {f(t1)} · {len(h.syms)} instruments · horizon {H} × 5m bars · "
      f"primary model **{h.cfg.primary.upper()}** · mode {h.cfg.mode}\n")
    w("All skill numbers use independent windows only (one per symbol per horizon) and are measured against the "
      "trailing base rates the model was shown. 90% bootstrap intervals.\n")
    for m in h.cfg.models:
        ev = eval_report(h, m)
        w(f"\n## {m.upper()}\n")
        w("| Question | Windows | Skill vs base | 90% CI | Verdict | AUC | ECE | w |")
        w("|---|---|---|---|---|---|---|---|")
        for q, r in ev["questions"].items():
            if r.get("n", 0) < 10:
                continue
            w(f"| {r['label']} | {r['n']} | {r['skill_base'] * 100:+.2f}% | [{r['skill_ci'][0] * 100:+.2f}, "
              f"{r['skill_ci'][1] * 100:+.2f}] | {r['verdict']} | {r.get('auc') or '—'} | {r.get('ece_cal') or '—'} | {r['weight']:.2f} |")
        p = ev["probes"]
        w(f"\nProbes: nested-bracket violations {p['nested_violation_rate'] * 100:.2f}% · direction/bracket agreement "
          f"{(p['dir_bracket_agreement'] or 0) * 100:.1f}% · mirror gap {p.get('mirror_gap_mean') or 0:.4f}")
        b = ev["baselines"]["summary"]
        w(f"\nRealised R per window (after costs): model side {b['model_side']['mean']:+.3f} · always long "
          f"{b['always_long']['mean']:+.3f} · always short {b['always_short']['mean']:+.3f} · base-rate policy "
          f"{b['base_policy']['mean'] if b['base_policy']['mean'] is not None else 'no trades'}")
        rk = ev["ev_ranking"]
        if rk.get("spearman") is not None:
            w(f"\nEV ranking: Spearman ρ = {rk['spearman']:+.3f} over {rk['n']} windows.")
    tr = trades_report(h)
    w("\n## Runs\n")
    w("| Run | Label | Trades | Net P&L | Win rate | Avg R |")
    w("|---|---|---|---|---|---|")
    for r in tr["runs"]:
        w(f"| {r['id']} | {r['label']} | {r['trades']} | {r['net_pnl']} | {r['win_rate']} | {r['avg_r']} |")
    ex = execution_quality(h)
    w("\n## Execution quality\n")
    w(f"Implementation shortfall {ex.get('is_bps_mean')} bp (mean) · fees {ex.get('fees')} · funding {ex.get('funding')} · "
      f"markouts {ex.get('markouts_bps')} · missed entries {ex.get('missed')}")
    if h.evo:
        w("\n## Self-improvement (champion / challenger)\n")
        w(f"Champion: **{h.evo.champion['id']}** · {h.evo.champion['label']} · challengers tested: {h.evo.tested}\n")
        for x in h.evo.lineage:
            if x["event"] in ("promote", "retire"):
                w(f"- {x['event'].upper()} {x['id']} ({x.get('change')}): Δ total log-loss {x.get('mean', 0):+.4f}/window, "
                  f"CI [{x.get('lo', 0):+.4f}, {x.get('hi', 0):+.4f}], n={x.get('n')}{' · ' + x['why'] if x.get('why') else ''}")
    w("\n---\nGenerated by Tessera. Paper trading on public market data; not investment advice.\n")
    return "\n".join(L)
