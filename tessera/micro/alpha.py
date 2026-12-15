"""
Self-improving tick alpha: an online ensemble that predicts the Bybit mid-price
move over several horizons (0.5 s … 60 s) from live order-book, trade-flow and
cross-venue features.

* Experts: recursive least squares (RLS) models on different feature families
  (book, flow, cross-venue, all) × two memory lengths. All experts of a horizon
  are updated in one batched tensor operation.
* Strictly prequential ("predict, then learn"): a forecast made at t is scored
  and used for learning only when its horizon has passed.
* The ensemble re-weights experts online by exponentially weighted squared loss
  with fixed-share mixing (Herbster & Warmuth 1998), so it shifts to whichever
  expert is working *now* and can recover an expert that comes back. Every change
  of the leading expert is logged as a promotion.
* Reported: information coefficient (IC), out-of-sample R², hit rate, the IC
  decay curve across horizons, and a tradability check that charges taker fees
  and the spread.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np

FEATURES = ["ofi1_100ms", "ofi1_1s", "mlofi_2_5_1s", "imb_l1", "imb_l5", "wmid_dev", "micro_adj",
            "flow_1s", "flow_5s", "hawkes_imb", "ret_1s", "ret_5s", "spread",
            "lead_binance_200ms", "lead_binance_1s", "lead_okx_1s", "lead_binspot_1s", "lead_coinbase_1s",
            "basis_binance"]
D = len(FEATURES)
FAMILIES = {
    "book": ["ofi1_100ms", "ofi1_1s", "mlofi_2_5_1s", "imb_l1", "imb_l5", "wmid_dev", "micro_adj", "spread"],
    "flow": ["flow_1s", "flow_5s", "hawkes_imb", "ret_1s", "ret_5s"],
    "cross": ["lead_binance_200ms", "lead_binance_1s", "lead_okx_1s", "lead_binspot_1s", "lead_coinbase_1s",
              "basis_binance"],
    "all": FEATURES,
}
MEMORY = {"fast": 0.9995, "slow": 0.99995}        # effective memory ≈ 1/(1-λ) samples: 200 s, 2000 s at 10 Hz
EXPERTS = [(f, m) for f in FAMILIES for m in MEMORY]
HORIZONS_S = [0.5, 1, 2, 5, 10, 30, 60]
STEP_S = 0.1


class _Scaler:
    """Exponentially weighted standardisation (long memory, no look-ahead)."""

    def __init__(self, d, lam=0.9999):
        self.m = np.zeros(d); self.v = np.ones(d); self.n = 0; self.lam = lam

    def __call__(self, x):
        x = np.where(np.isfinite(x), x, 0.0)
        self.n += 1
        a = max(1 - self.lam, 1.0 / self.n)
        self.m += a * (x - self.m)
        self.v += a * ((x - self.m) ** 2 - self.v)
        return np.clip((x - self.m) / np.sqrt(np.maximum(self.v, 1e-12)), -5, 5)


class HorizonBank:
    """All experts for one horizon, as batched RLS."""

    def __init__(self, h_steps: int, delta: float = 100.0):
        E = len(EXPERTS)
        self.h = h_steps
        self.mask = np.zeros((E, D + 1))
        for e, (fam, _) in enumerate(EXPERTS):
            for f in FAMILIES[fam]:
                self.mask[e, FEATURES.index(f)] = 1
            self.mask[e, D] = 1                                      # intercept
        self.lam = np.array([MEMORY[m] for _, m in EXPERTS])[:, None, None]
        self.P = np.repeat(np.eye(D + 1)[None] * delta, E, 0) * self.mask[:, :, None] * self.mask[:, None, :]
        self.w = np.zeros((E, D + 1))
        self.logw = np.zeros(E)                                      # ensemble log-weights
        self.loss = np.zeros(E + 1)                                  # EW squared loss (experts + ensemble)
        self.leader = None
        self.n_upd = 0
        # scored history: (pred_ens, pred_experts..., y) at independent-ish spacing
        self.hist = deque(maxlen=4000)
        self.hist_all = deque(maxlen=20000)

    def predict(self, x):
        xe = x[None, :] * self.mask
        pe = np.einsum("ed,ed->e", xe, self.w)
        wn = np.exp(self.logw - self.logw.max()); wn /= wn.sum()
        return float(wn @ pe), pe, wn

    def update(self, x, y, pe, pens, eta=0.5, share=0.002):
        xe = x[None, :] * self.mask                                  # (E, D+1)
        Px = np.einsum("eij,ej->ei", self.P, xe)
        denom = self.lam[:, 0, 0] + np.einsum("ei,ei->e", xe, Px)
        k = Px / denom[:, None]
        err = y - np.einsum("ed,ed->e", xe, self.w)
        self.w += k * err[:, None]
        self.P = (self.P - np.einsum("ei,ej->eij", k, Px)) / self.lam
        self.P *= self.mask[:, :, None] * self.mask[:, None, :]
        # fixed-share exponentially weighted forecaster on scaled squared loss
        sq = (y - pe) ** 2
        scale = max(np.mean(sq), 1e-9)
        self.logw -= eta * sq / scale
        w = np.exp(self.logw - self.logw.max()); w /= w.sum()
        w = (1 - share) * w + share / len(w)
        self.logw = np.log(w)
        self.loss = 0.999 * self.loss + 0.001 * np.append(sq, (y - pens) ** 2)
        self.n_upd += 1
        self.hist_all.append((pens, y))
        if self.n_upd % self.h == 0:
            self.hist.append((pens, *pe, y))
        lead = int(np.argmax(w))
        changed = self.leader is not None and lead != self.leader
        self.leader = lead
        return changed


def _ic(a, b):
    if len(a) < 30:
        return None
    sa, sb = np.std(a), np.std(b)
    if sa < 1e-12 or sb < 1e-12:
        return None
    return float(np.corrcoef(a, b)[0, 1])


class TickAlpha:
    def __init__(self, coin: str, log=None):
        self.coin = coin
        self.scaler = _Scaler(D)
        self.banks = {h: HorizonBank(max(1, round(h / STEP_S))) for h in HORIZONS_S}
        maxh = max(b.h for b in self.banks.values())
        self.xbuf = deque(maxlen=maxh + 2)       # (step, x_scaled, mid, preds per horizon)
        self.step = 0
        self.log = log or (lambda *a: None)
        self.last_pred = {}
        self.trade = {h: {"n": 0, "net_bps": 0.0, "gross_bps": 0.0, "hits": 0} for h in (5, 30, 60)}

    def on_tick(self, x_raw: np.ndarray, mid: float, cost_bps: float) -> dict:
        """Called every 100 ms with raw features and the current mid. Returns predictions (bps)."""
        self.step += 1
        x = np.append(self.scaler(x_raw), 1.0)
        preds = {}
        for h, bank in self.banks.items():
            pens, pe, wn = bank.predict(x)
            preds[h] = (pens, pe)
        self.xbuf.append((self.step, x, mid, preds))
        # learn from forecasts whose horizon has just passed
        for h, bank in self.banks.items():
            j = len(self.xbuf) - 1 - bank.h
            if j < 0:
                continue
            st, xo, mo, po = self.xbuf[j]
            if self.step - st != bank.h or not (mo > 0 and mid > 0):
                continue
            y = 1e4 * math.log(mid / mo)
            pens, pe = po[h]
            if bank.update(xo, y, pe, pens):
                fam, mem = EXPERTS[bank.leader]
                self.log("info", f"{self.coin} tick-alpha {h:g}s: expert {fam}/{mem} now leads the ensemble")
            if h in self.trade and abs(pens) > cost_bps:
                g = math.copysign(1, pens) * y
                t = self.trade[h]
                t["n"] += 1; t["gross_bps"] += g; t["net_bps"] += g - cost_bps; t["hits"] += g > 0
        self.last_pred = {h: p[0] for h, p in preds.items()}
        return self.last_pred

    def report(self) -> dict:
        out = {"coin": self.coin, "features": FEATURES, "experts": [f"{f}/{m}" for f, m in EXPERTS],
               "horizons": HORIZONS_S, "steps": self.step, "by_h": {}, "trade": {}}
        for h, bank in self.banks.items():
            hs = np.array(bank.hist) if bank.hist else np.zeros((0, len(EXPERTS) + 2))
            ha = np.array(bank.hist_all) if bank.hist_all else np.zeros((0, 2))
            wn = np.exp(bank.logw - bank.logw.max()); wn /= wn.sum()
            r = {"n_scored": len(ha), "n_indep": len(hs), "weights": wn.round(4).tolist(),
                 "leader": f"{EXPERTS[int(np.argmax(wn))][0]}/{EXPERTS[int(np.argmax(wn))][1]}",
                 "pred_now": self.last_pred.get(h)}
            if len(ha) >= 50:
                p, y = ha[:, 0], ha[:, 1]
                r["ic_all"] = _ic(p, y)
                r["r2_oos"] = float(1 - np.sum((y - p) ** 2) / max(np.sum(y ** 2), 1e-12))
                nz = np.abs(y) > 1e-9
                r["hit_rate"] = float(np.mean(np.sign(p[nz]) == np.sign(y[nz]))) if nz.sum() > 20 else None
                r["y_std_bps"] = float(np.std(y))
            if len(hs) >= 30:
                r["ic"] = _ic(hs[:, 0], hs[:, -1])
                r["ic_experts"] = [_ic(hs[:, 1 + e], hs[:, -1]) for e in range(len(EXPERTS))]
                # bootstrap CI of the ensemble IC on independent windows
                rng = np.random.default_rng(0)
                n = len(hs)
                bs = []
                for _ in range(200):
                    i = rng.integers(0, n, n)
                    v = _ic(hs[i, 0], hs[i, -1])
                    if v is not None:
                        bs.append(v)
                if bs:
                    r["ic_lo"], r["ic_hi"] = float(np.percentile(bs, 5)), float(np.percentile(bs, 95))
            # expert coefficients of the leader ("all" family, slow memory) for interpretability
            e_all = EXPERTS.index(("all", "slow"))
            r["coef_all"] = dict(zip(FEATURES, bank.w[e_all, :D].round(4).tolist()))
            out["by_h"][str(h)] = r
        for h, t in self.trade.items():
            out["trade"][str(h)] = {**t, "avg_net_bps": t["net_bps"] / t["n"] if t["n"] else None,
                                    "avg_gross_bps": t["gross_bps"] / t["n"] if t["n"] else None,
                                    "hit": t["hits"] / t["n"] if t["n"] else None}
        return out
