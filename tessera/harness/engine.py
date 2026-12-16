"""
The decision engine. One code path serves both the walk-forward backfill and the
live forward test: `run_block(t0, t1)` processes closed bars t0..t1-1.

Per bar and symbol:
  market state (+ events, funding, cross-section) → every model answers every
  question → blend with base rates (weights fitted on past labelled windows) →
  policy (EV in R after costs, hard gates, soft gates, triggers, filters, dynamic
  sizing) → broker (capped IOC or post-only maker entry, bracket anchored to the
  fill, break-even, time stop, funding) → later, the market labels every forecast
  and it is scored, traded or not.

Model slots: LOGIT and GBM baselines, ENS (simplex blend of both + base rates)
and EVO (the current champion of the self-improvement loop, see evolve.py).

Nothing uses information from the future: models train on labels matured before
the block, base rates and calibration use only matured windows, GARCH is fitted on
the warm-up only, events/features are causal, funding uses settled rates, and
backfill entries fill on the *next* bar.
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field

import numpy as np

from . import metrics as M
from .events import EVENTS, bar_events, cross_sectional_rank, regime
from .evolve import Evolution
from .models import BASELINE_SPECS, QuestionModels, blend, fit_simplex, fit_weight
from .quant import (FEATURES_ALL, H, K, K_STOP, QUESTIONS, RR, STOP, TARGET, TIME, ev_r, features, fit_garch,
                    garch_sigma, labels)

DAY = 288  # 5-minute bars per day


@dataclass
class Config:
    models: tuple = ("logit", "gbm", "ens", "evo")
    primary: str = "evo"
    mode: str = "strict"                # strict | explore
    warmup_days: int = 7
    retrain_every: int = 2 * DAY
    base_window: int = 7 * DAY
    min_windows: int = 30
    # policy
    min_edge_r: float = 0.10
    min_dir_margin: float = 0.0         # strict: P(up) must favour the side by this much
    trade_trigger: str = "all"          # all | events
    require_big_move: bool = False      # strict: calibrated P(big) above its base rate
    allowed_regimes: tuple = ()         # empty = all
    drift_action: str = "pause"         # pause | base
    # execution
    entry_mode: str = "taker"           # taker (capped IOC) | maker (post-only at the touch)
    max_entry_slip_bps: float = 10.0    # IOC price cap
    be_trigger_r: float = 1.0           # move the stop to break-even after +1R (0 = off)
    be_offset_bps: float = 5.0
    funding: bool = True
    # risk
    risk_pct: float = 0.005
    explore_risk_mult: float = 0.25
    dynamic_sizing: bool = True
    dd_throttle: float = 0.01           # halve size once the run is down 1% of equity
    max_positions: int = 4
    max_same_side: int = 3
    max_open_risk: float = 0.02
    max_leverage: float = 3.0
    max_notional: float = 25_000.0
    daily_loss_limit: float = 0.03
    equity0: float = 10_000.0
    # costs
    taker_fee: float = 0.00055
    maker_fee: float = 0.0002
    slippage: float = 0.0002
    # drift
    ph_lambda: float = 3.0
    ph_delta: float = 0.005
    # self-improvement
    evolution: bool = True
    n_challengers: int = 2


@dataclass
class Position:
    symbol: str
    side: int
    t_entry: int
    entry: float
    stop: float
    target: float
    qty: float
    risk: float
    fees: float
    mode: str
    ev: float
    p_target: float
    expiry: int
    model: str
    stop0: float = 0.0
    decision_px: float = 0.0
    entry_mode: str = "taker"
    run: int = 1
    sizing: str = ""
    events: str = ""
    regime: str = ""
    funding: float = 0.0
    be: bool = False
    mfe_r: float = 0.0
    mae_r: float = 0.0
    i_entry: int = 0


@dataclass
class Trade:
    symbol: str
    side: int
    t_entry: int
    t_exit: int
    entry: float
    exit: float
    qty: float
    pnl: float
    fees: float
    r: float
    reason: str
    mode: str
    ev: float
    p_target: float
    slippage_bps: float
    model: str
    decision_px: float = 0.0
    is_bps: float = 0.0
    entry_mode: str = "taker"
    funding: float = 0.0
    mfe_r: float = 0.0
    mae_r: float = 0.0
    run: int = 1
    sizing: str = ""
    events: str = ""
    regime: str = ""
    be: bool = False
    i_entry: int = 0
    venue: str = "paper"


class Harness:
    def __init__(self, panel: dict, ts: np.ndarray, cfg: Config | None = None, funding: dict | None = None):
        self.cfg = cfg or Config()
        self.syms = list(panel)
        self.mkt = "BTCUSDT" if "BTCUSDT" in panel else self.syms[0]
        self.ts = ts.astype(np.int64)
        self.bars = {s: panel[s] for s in self.syms}
        self.funding = funding or {}
        self.garch: dict = {}
        self.n_processed = 0
        self.models: dict = {}
        self.last_train = -10 ** 9
        self.weights = {m: {q: 0.5 for q in QUESTIONS} for m in self.cfg.models}
        self.ens_w = {q: [0.25, 0.25] for q in QUESTIONS}
        self.weight_hist: list = []
        self.validated: dict = {s: False for s in self.syms}
        self.valid_stats: dict = {}
        self.ph = M.PageHinkley(self.cfg.ph_delta, self.cfg.ph_lambda)
        self.ph_series: list = []
        self.drift_paused = False
        self.killed = False
        self.positions: dict[str, Position] = {}
        self.pending: dict = {}
        self.trades: list[Trade] = []
        self.missed: list = []
        self.cash = self.cfg.equity0
        self.equity_curve: list = []
        self.day = None
        self.day_start_equity = self.cfg.equity0
        self.day_pnl = 0.0
        self.events: list = []
        self.train_log: list = []
        self.importance_hist: list = []
        self.runs = [{"id": 1, "label": "Walk-forward backfill", "t_start": None, "config": asdict(self.cfg),
                      "equity_start": self.cfg.equity0}]
        self.run_id = 1
        self.run_peak = self.cfg.equity0
        self.evo = Evolution(BASELINE_SPECS["gbm"], n_challengers=self.cfg.n_challengers) if self.cfg.evolution else None
        self.executor = None            # live venue executor (broker/executor.py), attached by the live engine
        self._alloc(len(self.ts))
        self.recompute()

    # ================================================================ arrays
    def _alloc(self, n: int) -> None:
        S = len(self.syms)
        self.P = {m: {q: np.full((S, n, K[q]), np.nan, np.float32) for q in QUESTIONS} for m in self.cfg.models}
        self.C = {m: {q: np.full((S, n, K[q]), np.nan, np.float32) for q in QUESTIONS} for m in self.cfg.models}
        self.gap = {m: np.full((S, n), np.nan) for m in self.cfg.models}
        self.ev = np.full((S, n, 2), np.nan)            # primary model EV long / short
        self.decision = np.zeros((S, n), dtype=np.int8)  # 0 none 1 long -1 short 2/-2 explore
        self.run_of = np.zeros(n, dtype=np.int16)
        self.reason = {}

    def _grow(self, extra: int) -> None:
        S = len(self.syms)
        for m in self.cfg.models:
            for q in QUESTIONS:
                for A in (self.P, self.C):
                    A[m][q] = np.concatenate([A[m][q], np.full((S, extra, K[q]), np.nan, np.float32)], axis=1)
            self.gap[m] = np.concatenate([self.gap[m], np.full((S, extra), np.nan)], axis=1)
        if self.evo:
            for pid in self.evo.preds:
                for q in QUESTIONS:
                    self.evo.preds[pid][q] = np.concatenate(
                        [self.evo.preds[pid][q], np.full((S, extra, K[q]), np.nan, np.float32)], axis=1)
        self.ev = np.concatenate([self.ev, np.full((S, extra, 2), np.nan)], axis=1)
        self.decision = np.concatenate([self.decision, np.zeros((S, extra), dtype=np.int8)], axis=1)
        self.run_of = np.concatenate([self.run_of, np.zeros(extra, dtype=np.int16)])

    def append_bars(self, new_panel: dict) -> int:
        """Append newly closed bars (live mode). Returns number of new bars."""
        last = self.ts[-1]
        common = None
        for s in self.syms:
            a = new_panel[s]
            t = a[a[:, 0] > last, 0].astype(np.int64)
            common = t if common is None else np.intersect1d(common, t)
        if common is None or not len(common):
            return 0
        for s in self.syms:
            a = new_panel[s]
            idx = np.searchsorted(a[:, 0].astype(np.int64), common)
            self.bars[s] = np.vstack([self.bars[s], a[idx]])
        self.ts = np.concatenate([self.ts, common])
        self._grow(len(common))
        self.recompute()
        return len(common)

    def _funding_series(self, s: str) -> np.ndarray:
        """Last *settled* funding rate known at each bar close."""
        f = self.funding.get(s)
        out = np.zeros(len(self.ts))
        if f is None or not len(f):
            return out
        close_t = self.ts + 300_000
        k = np.searchsorted(f[:, 0], close_t, side="right") - 1
        out[k >= 0] = f[k[k >= 0], 1]
        return out

    def recompute(self) -> None:
        """σ, features (+events, funding, cross-section), labels, regimes and base rates (all causal)."""
        W = self.cfg.warmup_days * DAY
        mk = self.bars[self.mkt][:, 4]
        self.sigma, self.X, self.Y, self.EV, self.REG = {}, {}, {}, {}, {}
        base = {}
        for s in self.syms:
            b = self.bars[s]
            r = np.diff(np.log(b[:, 4]), prepend=np.nan)
            if s not in self.garch:
                self.garch[s] = fit_garch(r[1:min(W, len(r))])
            self.sigma[s] = garch_sigma(r, self.garch[s])
            base[s] = features(b, self.sigma[s], mk)
            self.EV[s] = bar_events(b, self.sigma[s])
            self.REG[s] = regime(base[s][:, 10], base[s][:, 13])
            self.Y[s] = labels(b, self.sigma[s])
        xs12 = cross_sectional_rank(np.stack([base[s][:, 2] for s in self.syms]))
        xs48 = cross_sectional_rank(np.stack([base[s][:, 3] for s in self.syms]))
        for i, s in enumerate(self.syms):
            fr = self._funding_series(s)
            fz = np.clip(fr / 1e-4, -8, 8)              # funding in bp per settlement
            self.X[s] = np.column_stack([base[s], self.EV[s], fz, xs12[i], xs48[i]])
            self.X[s][:300] = np.nan
        self._base_rates()

    def _base_rates(self, alpha: float = 20.0) -> None:
        """Trailing class frequencies of *matured* labels, shrunk toward the pooled rate."""
        n, Wb = len(self.ts), self.cfg.base_window
        self.B = {}
        for q in QUESTIONS:
            k = K[q]
            cs, cn = [], []
            for s in self.syms:
                y = self.Y[s][q]
                v = np.isfinite(y)
                oh = np.zeros((n, k))
                oh[v, y[v].astype(int)] = 1
                cs.append(np.vstack([np.zeros((1, k)), np.cumsum(oh, 0)]))
                cn.append(np.concatenate([[0], np.cumsum(v)]))
            t = np.arange(n)
            hi = np.clip(t - H + 1, 0, n)          # labels j <= t-H are known at t
            lo = np.clip(hi - Wb, 0, n)
            pool_s = sum(c[hi] - c[lo] for c in cs)
            pool_n = sum(c[hi] - c[lo] for c in cn)[:, None]
            prior = np.where(pool_n > 0, pool_s / np.maximum(pool_n, 1), 1.0 / k)
            self.B[q] = np.stack([(cs[i][hi] - cs[i][lo] + alpha * prior) /
                                  ((cn[i][hi] - cn[i][lo])[:, None] + alpha) for i in range(len(self.syms))])

    # ============================================================== learning
    def _train_rows(self, cut: int, window_days):
        lo = 0 if not window_days else max(0, cut - window_days * DAY)
        X = np.vstack([self.X[s][lo:cut] for s in self.syms])
        Y = {q: np.concatenate([self.Y[s][q][lo:cut] for s in self.syms]) for q in QUESTIONS}
        return X, Y

    def _train(self, t0: int) -> None:
        cut = t0 - H + 1
        t = time.perf_counter()
        trained = {}
        for m in ("logit", "gbm"):
            if m in self.cfg.models:
                X, Y = self._train_rows(cut, None)
                self.models[m] = QuestionModels(BASELINE_SPECS[m]).fit(X, Y)
                trained[_key(BASELINE_SPECS[m])] = self.models[m]
        if self.evo:
            self.evo.ensure_challengers(t0)
            self.evo_models = {}
            for spec in self.evo.specs():
                k = _key(spec)
                if k not in trained:
                    X, Y = self._train_rows(cut, spec.get("window_days"))
                    trained[k] = QuestionModels(spec).fit(X, Y)
                self.evo_models[spec["id"]] = trained[k]
            if t0 > self.cfg.warmup_days * DAY and (len(self.importance_hist) == 0 or len(self.train_log) % 3 == 0):
                X, Y = self._train_rows(cut, 2)
                self.importance_hist.append({"t": int(self.ts[min(t0, len(self.ts) - 1)]), "model": self.evo.champion["id"],
                                             "groups": self.evo_models[self.evo.champion["id"]].importance(X, Y)})
        self.last_train = t0
        self.train_log.append({"t": int(self.ts[min(t0, len(self.ts) - 1)]), "rows": int(cut * len(self.syms)),
                               "models": len(trained), "seconds": round(time.perf_counter() - t, 2)})
        self._fit_weights(t0)
        self.ph.reset()
        if self.drift_paused:
            self.drift_paused = False
            self.log("info", "Retrained models; drift pause cleared")

    def _indep_mask(self, t_upto: int) -> np.ndarray:
        idx = np.arange(len(self.ts))
        return (idx % H == 0) & (idx <= t_upto - H)

    def _collect(self, A, q, mask):
        pm, pb, ys = [], [], []
        for i, s in enumerate(self.syms):
            P = A[i]
            y = self.Y[s][q]
            ok = mask & np.isfinite(P[:, 0]) & np.isfinite(y)
            pm.append(P[ok]); pb.append(self.B[q][i][ok]); ys.append(y[ok])
        return np.vstack(pm), np.vstack(pb), np.concatenate(ys)

    def _fit_weights(self, t0: int) -> None:
        mask = self._indep_mask(t0)
        for m in self.cfg.models:
            if m == "ens":
                continue
            for q in QUESTIONS:
                pm, pb, ys = self._collect(self.P[m][q], q, mask)
                if len(ys) >= self.cfg.min_windows:
                    self.weights[m][q] = fit_weight(pm, pb, ys)
        if "ens" in self.cfg.models:
            for q in QUESTIONS:
                a, pb, ys = self._collect(self.P["logit"][q], q, mask)
                b, _, _ = self._collect(self.P["gbm"][q], q, mask)
                if len(ys) >= self.cfg.min_windows and len(a) == len(b):
                    self.ens_w[q] = fit_simplex([a, b], pb, ys)
                self.weights["ens"][q] = float(sum(self.ens_w[q]))
        self.weight_hist.append({"t": int(self.ts[min(t0, len(self.ts) - 1)]),
                                 **{m: dict(self.weights[m]) for m in self.cfg.models},
                                 "ens_split": {q: list(v) for q, v in self.ens_w.items()}})

    def _validate(self, t: int) -> None:
        """A symbol is validated when the 90% bootstrap interval of the primary model's
        bracket skill vs base rates lies entirely above zero."""
        m = self.cfg.primary
        mask = self._indep_mask(t)
        for i, s in enumerate(self.syms):
            pm, pb, ys = [], [], []
            for q in ("long", "short"):
                C, y = self.C[m][q][i], self.Y[s][q]
                ok = mask & np.isfinite(C[:, 0]) & np.isfinite(y)
                pm.append(C[ok]); pb.append(self.B[q][i][ok]); ys.append(y[ok])
            pm, pb, ys = np.vstack(pm), np.vstack(pb), np.concatenate(ys).astype(int)
            sk, lo, hi = M.bootstrap_skill(pm, pb, ys, n_boot=300, cat=True)
            enough = len(ys) >= self.cfg.min_windows
            ok = enough and np.isfinite(lo) and lo > 0
            verdict = ("insufficient data" if not enough else "skill" if lo > 0 else "no skill" if hi < 0 else "undecided")
            if ok != self.validated[s]:
                self.log("good" if ok else "warn", f"{s} {'VALIDATED' if ok else 'lost validation'} "
                         f"(bracket skill {sk:+.3f}, 90% CI [{lo:+.3f}, {hi:+.3f}], n={len(ys)})")
            self.validated[s] = bool(ok)
            self.valid_stats[s] = {"skill": sk, "lo": lo, "hi": hi, "n": int(len(ys)), "verdict": verdict}

    def _drift_update(self, t: int) -> None:
        j = t - H
        if j < 0 or j % H:
            return
        m = self.cfg.primary
        d = []
        for i, s in enumerate(self.syms):
            for q in ("long", "short"):
                C, y = self.C[m][q][i, j], self.Y[s][q][j]
                if np.isfinite(C[0]) and np.isfinite(y):
                    b = self.B[q][i, j]
                    d.append(-math.log(max(C[int(y)], 1e-6)) + math.log(max(b[int(y)], 1e-6)))
        if not d:
            return
        ph = self.ph.update(float(np.mean(d)))
        self.ph_series.append((int(self.ts[t]), ph, float(np.mean(d))))
        if self.ph.alarm and not self.drift_paused:
            self.drift_paused = True
            if self.cfg.drift_action == "base":
                for q in ("long", "short"):
                    self.weights[m][q] = 0.0
                self.log("warn", f"Page-Hinkley drift alarm (PH={ph:.2f}); {m.upper()} bracket weight set to 0 "
                                 f"(trading on base rates) until retrain")
            else:
                self.log("warn", f"Page-Hinkley drift alarm (PH={ph:.2f} > λ={self.cfg.ph_lambda}); "
                                 f"strict trading paused until retrain")

    # ================================================================ policy
    def _equity(self, t: int) -> float:
        eq = self.cash
        for p in self.positions.values():
            c = self.bars[p.symbol][t, 4]
            eq += p.side * (c - p.entry) * p.qty
        return eq

    def _corr(self, a: str, b: str, t: int) -> float:
        n = 2 * DAY
        if t < n + 2:
            return 0.0
        ra = np.diff(np.log(self.bars[a][t - n:t + 1, 4]))
        rb = np.diff(np.log(self.bars[b][t - n:t + 1, 4]))
        if np.std(ra) == 0 or np.std(rb) == 0:
            return 0.0
        return float(np.corrcoef(ra, rb)[0, 1])

    def _decide(self, i: int, s: str, t: int):
        cfg, m = self.cfg, self.cfg.primary
        sig = self.sigma[s][t]
        price = self.bars[s][t, 4]
        stop_frac = K_STOP * sig * math.sqrt(H)
        pl, ps, pd = self.C[m]["long"][i, t], self.C[m]["short"][i, t], self.C[m]["dir"][i, t]
        if not (np.isfinite(pl[0]) and np.isfinite(stop_frac) and stop_frac > 0):
            return None
        evl = ev_r(pl, stop_frac, cfg.taker_fee, cfg.maker_fee, cfg.slippage)
        evs = ev_r(ps, stop_frac, cfg.taker_fee, cfg.maker_fee, cfg.slippage)
        self.ev[i, t] = (evl, evs)
        side, ev, p_t = (1, evl, pl[TARGET]) if evl >= evs else (-1, evs, ps[TARGET])
        gates = []
        if self.killed:
            gates.append("kill switch")
        if s in self.positions or s in self.pending:
            gates.append("position open")
        npos = len(self.positions) + len(self.pending)
        if npos >= cfg.max_positions:
            gates.append("max positions")
        same = sum(1 for p in self.positions.values() if p.side == side) + sum(1 for p in self.pending.values() if p["side"] == side)
        if same >= cfg.max_same_side:
            gates.append("max same-side positions")
        eq = self._equity(t)
        if sum(p.risk for p in self.positions.values()) >= cfg.max_open_risk * eq:
            gates.append("max open risk")
        if self.day_pnl <= -cfg.daily_loss_limit * self.day_start_equity:
            gates.append("daily loss limit")
        hard = list(gates)
        if ev < cfg.min_edge_r:
            gates.append(f"EV {ev:+.2f}R < {cfg.min_edge_r:.2f}R")
        if side * (pd[1] - 0.5) < cfg.min_dir_margin:
            gates.append("direction disagrees")
        if not self.validated[s]:
            gates.append("symbol not validated")
        if self.drift_paused and cfg.drift_action == "pause":
            gates.append("drift pause")
        evs_now = [EVENTS[k] for k in range(len(EVENTS)) if self.EV[s][t, k] != 0]
        if cfg.trade_trigger == "events" and not evs_now:
            gates.append("no market event")
        if cfg.require_big_move:
            pb = self.C[m]["big"][i, t, 1]
            if not pb > self.B["big"][i, t, 1]:
                gates.append("big move not favoured")
        if cfg.allowed_regimes:
            from .events import REGIMES
            rg = self.REG[s][t]
            if rg < 0 or REGIMES[rg] not in cfg.allowed_regimes:
                gates.append("regime filtered")
        if not gates:
            return side, ev, p_t, "strict", 1.0, stop_frac, price, evs_now
        if cfg.mode == "explore" and not hard:
            return side, ev, p_t, "explore", cfg.explore_risk_mult, stop_frac, price, evs_now
        self.reason[(i, t)] = gates[0]
        return None

    def _size(self, s, side, t, ev, mode, size_mult, equity):
        cfg = self.cfg
        parts = [f"base {cfg.risk_pct * 100:.2f}%"]
        mult = size_mult
        if mode == "explore":
            parts.append(f"explore ×{size_mult:g}")
        if cfg.dynamic_sizing:
            if mode == "strict":
                conf = float(np.clip(ev / max(cfg.min_edge_r, 1e-9), 0.5, 1.5))
                mult *= conf
                parts.append(f"conf ×{conf:.2f}")
            if self.X[s][t, 10] > 1.25:
                mult *= 0.5
                parts.append("high-vol ×0.5")
            dd = (self.run_peak - equity) / max(self.run_peak, 1e-9)
            if dd >= cfg.dd_throttle:
                mult *= 0.5
                parts.append(f"drawdown {dd * 100:.1f}% ×0.5")
            rho = sum(max(0.0, self._corr(s, p.symbol, t)) for p in self.positions.values() if p.side == side)
            if rho > 0:
                mult /= (1 + rho)
                parts.append(f"corr ÷{1 + rho:.2f}")
        return equity * cfg.risk_pct * mult, " · ".join(parts)

    # ================================================================ broker
    def _open(self, s: str, t: int, side: int, fill_ref: float, stop_frac: float, ev: float, p_t: float, mode: str,
              size_mult: float, decision_px: float, events: list, entry_mode: str = "taker", slip: float | None = None,
              t_ms: int | None = None) -> None:
        cfg = self.cfg
        slip = cfg.slippage if slip is None else slip
        entry = fill_ref + side * slip * fill_ref if entry_mode == "taker" else fill_ref
        stop_dist = stop_frac * entry
        equity = self._equity(t)
        risk, sizing = self._size(s, side, t, ev, mode, size_mult, equity)
        qty = risk / stop_dist
        cap = min(cfg.max_notional, cfg.max_leverage * equity)
        if qty * entry > cap:
            qty = cap / entry
            risk = qty * stop_dist
            sizing += f" · capped at ${cap:,.0f} notional"
        gate = getattr(self, "gate", None)          # live only: the independent pre-trade risk gateway
        if gate is not None:
            rep = gate.check({"symbol": s, "side": side, "qty": qty, "price": entry, "t_ms": t_ms}, gate.context(s))
            if not rep["ok"]:
                why = ", ".join(rep["failed"])
                self.log("warn", f"RISK GATEWAY REJECT {'LONG' if side > 0 else 'SHORT'} {s} ${qty * entry:,.0f}: {why}")
                self.missed.append({"symbol": s, "side": side, "t": int(t_ms or self.ts[t]), "i": t, "price": entry,
                                    "why": "risk gateway: " + why, "mode": mode})
                return
        fees = (cfg.taker_fee if entry_mode == "taker" else cfg.maker_fee) * entry * qty
        self.cash -= fees
        rg = self.REG[s][t]
        from .events import REGIMES
        self.positions[s] = Position(s, side, int(t_ms or self.ts[t]), entry, entry - side * stop_dist,
                                     entry + side * RR * stop_dist, qty, risk, fees, mode, ev, p_t, t + H,
                                     cfg.primary, stop0=entry - side * stop_dist, decision_px=decision_px,
                                     entry_mode=entry_mode, run=self.run_id, sizing=sizing, events=",".join(events),
                                     regime=REGIMES[rg] if rg >= 0 else "", i_entry=t)
        self.log("trade", f"OPEN {'LONG' if side > 0 else 'SHORT'} {s} @ {entry:.6g} ({entry_mode}) · stop "
                          f"{entry - side * stop_dist:.6g} · target {entry + side * RR * stop_dist:.6g} · EV {ev:+.2f}R · "
                          f"{mode} · risk ${risk:.2f} ({sizing})")
        if self.executor is not None:
            self.executor.on_open(self.positions[s])

    def _close(self, p: Position, t_ms: int, px: float, reason: str, fee_rate: float, slip: float) -> None:
        exit_px = px - p.side * slip * px
        fee = fee_rate * exit_px * p.qty
        gross = p.side * (exit_px - p.entry) * p.qty
        self.cash += gross - fee
        pnl = gross - fee - p.fees - p.funding
        self.day_pnl += pnl
        r_den = abs(p.entry - p.stop0) * p.qty
        tr = Trade(p.symbol, p.side, p.t_entry, int(t_ms), p.entry, exit_px, p.qty, pnl, fee + p.fees,
                   pnl / max(r_den, 1e-12), reason, p.mode, p.ev, p.p_target, slip * 1e4, p.model,
                   decision_px=p.decision_px, is_bps=p.side * (p.entry / p.decision_px - 1) * 1e4 if p.decision_px else 0.0,
                   entry_mode=p.entry_mode, funding=p.funding, mfe_r=p.mfe_r, mae_r=p.mae_r, run=p.run,
                   sizing=p.sizing, events=p.events, regime=p.regime, be=p.be, i_entry=p.i_entry,
                   venue="paper" if self.executor is None else self.executor.venue_name())
        self.trades.append(tr)
        del self.positions[p.symbol]
        self.log("trade", f"CLOSE {p.symbol} {reason} @ {exit_px:.6g} · {tr.r:+.2f}R · P&L {pnl:+.2f}")
        if self.executor is not None:
            self.executor.on_close(p, reason)

    def _funding_charge(self, p: Position, t0_ms: int, t1_ms: int, px: float) -> None:
        f = self.funding.get(p.symbol)
        if not self.cfg.funding or f is None or not len(f):
            return
        k0, k1 = np.searchsorted(f[:, 0], [t0_ms, t1_ms], side="right")
        for k in range(k0, k1):
            amt = p.side * f[k, 1] * p.qty * px          # longs pay positive funding
            p.funding += amt
            self.cash -= amt

    def _track(self, p: Position, hi: float, lo: float) -> None:
        d = abs(p.entry - p.stop0)
        fav = (hi - p.entry) if p.side > 0 else (p.entry - lo)
        adv = (p.entry - lo) if p.side > 0 else (hi - p.entry)
        p.mfe_r = max(p.mfe_r, fav / d)
        p.mae_r = max(p.mae_r, adv / d)
        cfg = self.cfg
        if cfg.be_trigger_r > 0 and not p.be and fav >= cfg.be_trigger_r * d:
            p.stop = p.entry + p.side * cfg.be_offset_bps * 1e-4 * p.entry
            p.be = True
            if self.executor is not None:
                self.executor.on_break_even(p.symbol, p.stop)
            self.log("info", f"{p.symbol} stop → break-even +{cfg.be_offset_bps:g}bp after +{cfg.be_trigger_r:g}R")

    def _manage_bar(self, s: str, t: int) -> None:
        """Fill pending entries on this bar, then resolve brackets on its range (stop first if both)."""
        cfg = self.cfg
        o, h, l, c = self.bars[s][t, 1:5]
        if s in self.pending and "t_post" not in self.pending[s]:      # live maker orders fill on prices
            a = self.pending.pop(s)
            side, dpx = a["side"], a["decision_px"]
            if a["entry_mode"] == "maker":
                lim = dpx
                if (side > 0 and l < lim) or (side < 0 and h > lim):       # traded through: a resting order fills
                    self._open(s, t, fill_ref=lim, **{k: v for k, v in a.items() if k not in ("decision_px",)},
                               decision_px=dpx)
                else:
                    self.missed.append({"symbol": s, "side": side, "t": int(self.ts[t]), "i": t - 1, "price": lim,
                                        "why": "maker order not filled", "mode": a["mode"]})
            else:
                cap = dpx * (1 + side * cfg.max_entry_slip_bps * 1e-4)
                if (side > 0 and o > cap) or (side < 0 and o < cap):
                    self.missed.append({"symbol": s, "side": side, "t": int(self.ts[t]), "i": t - 1, "price": o,
                                        "why": f"open beyond IOC cap ({cfg.max_entry_slip_bps:g}bp)", "mode": a["mode"]})
                else:
                    self._open(s, t, fill_ref=o, **{k: v for k, v in a.items() if k not in ("decision_px",)},
                               decision_px=dpx)
        p = self.positions.get(s)
        if p is None:
            return
        self._funding_charge(p, int(self.ts[t - 1]) + 300_000 if t > 0 else int(self.ts[t]), int(self.ts[t]) + 300_000, c)
        hit_stop = (l <= p.stop) if p.side > 0 else (h >= p.stop)
        hit_tgt = (h >= p.target) if p.side > 0 else (l <= p.target)
        if hit_stop:
            self._close(p, self.ts[t], p.stop, "stop" if not p.be else "break-even", cfg.taker_fee, cfg.slippage)
        elif hit_tgt:
            self._close(p, self.ts[t], p.target, "target", cfg.maker_fee, 0.0)
        elif t >= p.expiry:
            self._close(p, self.ts[t], c, "time", cfg.taker_fee, cfg.slippage / 2)
        else:
            self._track(p, h, l)

    def on_price(self, s: str, px: float, t_ms: int) -> None:
        """Live: resolve brackets and break-even on every price update."""
        p = self.positions.get(s)
        if p is None:
            return
        cfg = self.cfg
        if (p.side > 0 and px <= p.stop) or (p.side < 0 and px >= p.stop):
            self._close(p, t_ms, p.stop, "stop" if not p.be else "break-even", cfg.taker_fee, cfg.slippage)
        elif (p.side > 0 and px >= p.target) or (p.side < 0 and px <= p.target):
            self._close(p, t_ms, p.target, "target", cfg.maker_fee, 0.0)
        else:
            self._track(p, px, px)

    def close_all(self, reason: str = "kill") -> None:
        t = self.n_processed
        for p in list(self.positions.values()):
            self._close(p, int(time.time() * 1000), float(self.bars[p.symbol][t, 4]), reason, self.cfg.taker_fee,
                        self.cfg.slippage)
        self.pending.clear()

    # ================================================================ runs
    def new_run(self, label: str) -> bool:
        if self.positions or self.pending:
            return False
        eq = self._equity(self.n_processed)
        self.run_id += 1
        self.runs.append({"id": self.run_id, "label": label, "t_start": int(self.ts[self.n_processed]),
                          "config": asdict(self.cfg), "equity_start": eq})
        self.run_peak = eq
        self.log("info", f"Run {self.run_id} started: {label}")
        return True

    # ================================================================ main
    def _predict_block(self, t0: int, t1: int) -> None:
        cfg = self.cfg
        for i, s in enumerate(self.syms):
            Xb = self.X[s][t0:t1]
            for m in ("logit", "gbm"):
                if m in cfg.models:
                    P, gap = self.models[m].predict(Xb)
                    self.gap[m][i, t0:t1] = gap
                    for q in QUESTIONS:
                        self.P[m][q][i, t0:t1] = P[q]
            if self.evo:
                for spec in self.evo.specs():
                    pid = spec["id"]
                    P, gap = self.evo_models[pid].predict(Xb)
                    if pid not in self.evo.preds:
                        self.evo.preds[pid] = {q: np.full((len(self.syms), len(self.ts), K[q]), np.nan, np.float32)
                                               for q in QUESTIONS}
                    for q in QUESTIONS:
                        self.evo.preds[pid][q][i, t0:t1] = P[q]
                    if pid == self.evo.champion["id"] and "evo" in cfg.models:
                        self.gap["evo"][i, t0:t1] = gap
                        for q in QUESTIONS:
                            self.P["evo"][q][i, t0:t1] = P[q]
            for q in QUESTIONS:
                Bq = self.B[q][i, t0:t1]
                for m in cfg.models:
                    if m == "ens":
                        a, b = self.ens_w[q]
                        Pl, Pg = self.P["logit"][q][i, t0:t1], self.P["gbm"][q][i, t0:t1]
                        self.C["ens"][q][i, t0:t1] = a * Pl + b * Pg + (1 - a - b) * Bq
                        self.P["ens"][q][i, t0:t1] = (a * Pl + b * Pg) / (a + b) if a + b > 0 else 0.5 * (Pl + Pg)
                    else:
                        self.C[m][q][i, t0:t1] = blend(self.P[m][q][i, t0:t1], Bq, self.weights[m][q])

    def run_block(self, t0: int, t1: int, live_quotes: dict | None = None, now_ms: int | None = None) -> None:
        cfg = self.cfg
        if not self.models or t0 - self.last_train >= cfg.retrain_every:
            self._train(t0)
        self._predict_block(t0, t1)
        if self.runs[0]["t_start"] is None:
            self.runs[0]["t_start"] = int(self.ts[t0])
        for t in range(t0, t1):
            self.n_processed = t
            self.run_of[t] = self.run_id
            day = int(self.ts[t] // 86_400_000)
            if day != self.day:
                self.day, self.day_pnl = day, 0.0
                self.day_start_equity = self._equity(t)
                if t >= cfg.warmup_days * DAY + H:
                    self._validate(t)
                    if self.evo:
                        champ0 = self.evo.champion["id"]
                        self.evo.evaluate(t, self, self.log)
                        if self.evo.champion["id"] != champ0:
                            self._repredict_evo(t, t1)
                    if t > self.last_train:
                        self._fit_weights(t)
            self._drift_update(t)
            for i, s in enumerate(self.syms):
                self._manage_bar(s, t)
                d = self._decide(i, s, t)
                if d is None:
                    continue
                side, ev, p_t, mode, mult, stop_frac, price, evs = d
                self.decision[i, t] = side * (1 if mode == "strict" else 2)
                args = dict(side=side, stop_frac=stop_frac, ev=float(ev), p_t=float(p_t), mode=mode, size_mult=mult,
                            events=evs, entry_mode=cfg.entry_mode, decision_px=float(price))
                if live_quotes is None:
                    self.pending[s] = args          # backfill: fill on the next bar
                else:
                    q = live_quotes.get(s, {})
                    if cfg.entry_mode == "maker":
                        args["decision_px"] = q.get("bid" if side > 0 else "ask") or price
                        self.pending[s] = {**args, "t_post": now_ms or int(time.time() * 1000)}
                    else:
                        ref = q.get("ask" if side > 0 else "bid") or price
                        walk = q.get("walk", {}).get(side)
                        slip = cfg.slippage if walk is None else max(cfg.slippage, side * (walk / ref - 1))
                        if abs(ref / price - 1) * 1e4 > cfg.max_entry_slip_bps + 50:
                            self.missed.append({"symbol": s, "side": side, "t": int(self.ts[t]), "i": t, "price": ref,
                                                "why": "live price far from decision price", "mode": mode})
                            continue
                        a2 = {k: v for k, v in args.items() if k != "decision_px"}
                        self._open(s, t, fill_ref=ref, decision_px=float(price), slip=slip, t_ms=now_ms, **a2)
            eq = self._equity(t)
            self.run_peak = max(self.run_peak, eq)
            if t % 12 == 0 or t == t1 - 1:
                self.equity_curve.append((int(self.ts[t]), eq, self.cash))
        self.n_processed = t1 - 1

    def _repredict_evo(self, t: int, t1: int) -> None:
        """After a promotion, the EVO slot switches to the new champion from bar t on."""
        pid = self.evo.champion["id"]
        if pid not in self.evo.preds:
            return
        for i in range(len(self.syms)):
            for q in QUESTIONS:
                self.P["evo"][q][i, t:t1] = self.evo.preds[pid][q][i, t:t1]
                self.C["evo"][q][i, t:t1] = blend(self.P["evo"][q][i, t:t1], self.B[q][i, t:t1], self.weights["evo"][q])

    def on_live_price_pending(self, s: str, bid: float, ask: float, t_ms: int, maker_wait_ms: int = 60_000) -> None:
        """Live maker entries: fill when the market trades through the resting price, cancel after the wait."""
        a = self.pending.get(s)
        if a is None or "t_post" not in a:
            return
        side, lim = a["side"], a["decision_px"]
        if (side > 0 and ask <= lim) or (side < 0 and bid >= lim):
            self.pending.pop(s)
            a2 = {k: v for k, v in a.items() if k not in ("decision_px", "t_post")}
            self._open(s, self.n_processed, fill_ref=lim, decision_px=lim, t_ms=t_ms, **a2)
        elif t_ms - a["t_post"] > maker_wait_ms:
            self.pending.pop(s)
            self.missed.append({"symbol": s, "side": side, "t": t_ms, "i": self.n_processed, "price": lim,
                                "why": "maker order not filled (timeout)", "mode": a["mode"]})

    def backfill(self, progress=None) -> None:
        start = self.cfg.warmup_days * DAY
        n = len(self.ts)
        t = start
        self.log("info", f"Backfill: {len(self.syms)} symbols, {n - start} bars "
                         f"({(n - start) / DAY:.1f} days) walk-forward")
        while t < n:
            t1 = min(n, t + self.cfg.retrain_every)
            self.run_block(t, t1)
            if progress:
                progress(t1, n)
            t = t1

    def log(self, level: str, text: str, t_ms: int | None = None) -> None:
        if t_ms is None:
            k = min(max(self.n_processed, 0), len(self.ts) - 1)
            t_ms = int(self.ts[k]) if len(self.ts) else 0
        self.events.append({"t": t_ms, "level": level, "text": text})
        if len(self.events) > 5000:
            self.events = self.events[-4000:]

    def config_dict(self) -> dict:
        return asdict(self.cfg)

    def __getstate__(self):
        d = dict(self.__dict__)
        d["executor"] = None           # never pickle venue connections or keys
        d.pop("gate", None)            # the gateway is attached by the live engine each run
        return d


def _key(spec) -> str:
    return f"{spec['kind']}|{sorted(spec['params'].items())}|{sorted(spec['groups'])}|{spec.get('window_days')}"
