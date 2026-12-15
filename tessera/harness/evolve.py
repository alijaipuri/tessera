"""
Self-improvement loop: champion / challenger model evolution with statistical
promotion gates.

* The champion is the model that drives the EVO slot. Up to `n_challengers`
  mutated variants run beside it in shadow: trained on the same data at every
  retrain, forecasting every bar, never trading.
* A mutation changes one thing: model family, one hyper-parameter, adds or drops a
  feature group (including features the baseline never sees: market events,
  funding, cross-sectional momentum), or the training window.
* Promotion needs evidence, not a lucky streak: on independent matured windows
  since the challenger was born, the paired difference in total log loss (all six
  questions) must have its one-sided bootstrap interval entirely in the
  challenger's favour. The interval is widened for multiple testing (Bonferroni
  over every challenger ever tested), so the more ideas are tried, the harder it
  is to promote one.
* A challenger that is clearly worse, or still inconclusive after its evaluation
  budget, is retired and replaced by a new mutation.
* Every decision is logged in the lineage, with its evidence.
"""
from __future__ import annotations

import copy

import numpy as np

from .models import spec_label
from .quant import BASE_GROUPS, FEATURE_GROUPS, QUESTIONS

EXTRA_GROUPS = [g for g in FEATURE_GROUPS if g not in BASE_GROUPS]


def mutate(spec: dict, rng: np.random.Generator, uid: int) -> dict:
    s = copy.deepcopy(spec)
    s["id"] = f"m{uid:03d}"
    s["parent"] = spec["id"]
    ops = ["hyper", "hyper", "add_group", "drop_group", "family", "window"]
    op = ops[rng.integers(len(ops))]
    if op == "family":
        kind = rng.choice([k for k in ("logit", "gbm", "et") if k != s["kind"]])
        s["kind"] = str(kind)
        s["params"] = {"logit": {"C": 0.2}, "gbm": {"lr": 0.05, "leaves": 15, "iters": 120, "min_leaf": 300},
                       "et": {"trees": 80, "min_leaf": 200}}[s["kind"]]
        s["change"] = f"family → {s['kind']}"
    elif op == "hyper":
        p = s["params"]
        if s["kind"] == "logit":
            p["C"] = float(np.clip(p["C"] * rng.choice([0.25, 0.5, 2, 4]), 0.005, 20))
            s["change"] = f"C → {p['C']:g}"
        elif s["kind"] == "gbm":
            k = rng.choice(["lr", "leaves", "iters", "min_leaf"])
            if k == "lr":
                p["lr"] = float(np.clip(p["lr"] * rng.choice([0.5, 2]), 0.01, 0.3))
            elif k == "leaves":
                p["leaves"] = int(np.clip(p["leaves"] * rng.choice([0.5, 2]), 4, 63))
            elif k == "iters":
                p["iters"] = int(np.clip(p["iters"] * rng.choice([0.5, 2]), 40, 400))
            else:
                p["min_leaf"] = int(np.clip(p["min_leaf"] * rng.choice([0.5, 2]), 50, 2000))
            s["change"] = f"{k} → {p[k]}"
        else:
            k = rng.choice(["trees", "min_leaf"])
            p[k] = int(np.clip(p[k] * rng.choice([0.5, 2]), 20 if k == "trees" else 25, 200 if k == "trees" else 2000))
            s["change"] = f"{k} → {p[k]}"
    elif op == "add_group":
        cand = [g for g in FEATURE_GROUPS if g not in s["groups"]]
        if not cand:
            return mutate(spec, rng, uid)
        g = str(rng.choice(cand))
        s["groups"] = s["groups"] + [g]
        s["change"] = f"+ {g} features"
    elif op == "drop_group":
        if len(s["groups"]) <= 3:
            return mutate(spec, rng, uid)
        g = str(rng.choice(s["groups"]))
        s["groups"] = [x for x in s["groups"] if x != g]
        s["change"] = f"− {g} features"
    else:
        s["window_days"] = None if s.get("window_days") else int(rng.choice([7, 14]))
        s["change"] = f"training window → {s['window_days'] or 'all'}{' days' if s['window_days'] else ''}"
    s["label"] = spec_label(s)
    return s


class Evolution:
    def __init__(self, seed_spec: dict, n_challengers: int = 2, min_windows: int = 240, budget_windows: int = 1200,
                 alpha: float = 0.10, seed: int = 7):
        self.rng = np.random.default_rng(seed)
        champ = copy.deepcopy(seed_spec)
        champ["id"] = "m000"
        champ["parent"] = None
        champ["change"] = "seed (baseline GBM)"
        champ["label"] = spec_label(champ)
        self.uid = 1
        self.champion = champ
        self.challengers: list[dict] = []
        self.n_challengers = n_challengers
        self.min_windows = min_windows
        self.budget = budget_windows
        self.alpha = alpha
        self.tested = 0
        self.lineage: list = [{"event": "seed", "id": "m000", "label": champ["label"], "t": None}]
        self.preds: dict = {}            # id -> {q: (S, n, K) float32} raw forecasts
        self.born: dict = {"m000": 0}
        self.history: dict = {}          # id -> evaluation snapshots

    def ensure_challengers(self, t0: int) -> None:
        while len(self.challengers) < self.n_challengers:
            c = mutate(self.champion, self.rng, self.uid)
            self.uid += 1
            self.challengers.append(c)
            self.born[c["id"]] = t0
            self.lineage.append({"event": "spawn", "id": c["id"], "parent": self.champion["id"], "change": c["change"],
                                 "label": c["label"], "t": t0})

    def specs(self) -> list[dict]:
        return [self.champion] + self.challengers

    def evaluate(self, t: int, h, log) -> None:
        """Compare each challenger with the champion on independent matured windows since its birth."""
        mask_all = h._indep_mask(t)
        champ = self.champion["id"]
        for c in list(self.challengers):
            born = self.born[c["id"]]
            mask = mask_all & (np.arange(len(h.ts)) >= born)
            d = []
            for i, s in enumerate(h.syms):
                ok = mask.copy()
                for q in QUESTIONS:
                    ok &= np.isfinite(self.preds[c["id"]][q][i, :, 0]) & np.isfinite(self.preds[champ][q][i, :, 0]) \
                        & np.isfinite(h.Y[s][q])
                idx = np.nonzero(ok)[0]
                if not len(idx):
                    continue
                tot = np.zeros(len(idx))
                for q in QUESTIONS:
                    y = h.Y[s][q][idx].astype(int)
                    pc = self.preds[c["id"]][q][i, idx][np.arange(len(idx)), y]
                    pk = self.preds[champ][q][i, idx][np.arange(len(idx)), y]
                    tot += -np.log(np.clip(pk, 1e-6, 1)) + np.log(np.clip(pc, 1e-6, 1))   # >0: challenger better
                d.append(tot)
            if not d:
                continue
            d = np.concatenate(d)
            n = len(d)
            if n < self.min_windows:
                self.history[c["id"]] = {"n": n, "mean": float(d.mean()) if n else None}
                continue
            m = self.tested + 1
            q = self.alpha / m                       # Bonferroni across every challenger ever tested
            bs = self.rng.integers(0, n, (400, n))
            means = d[bs].mean(1)
            lo, hi = float(np.quantile(means, q)), float(np.quantile(means, 1 - q))
            snap = {"n": n, "mean": float(d.mean()), "lo": lo, "hi": hi, "q": q}
            self.history[c["id"]] = snap
            if lo > 0:
                self.tested += 1
                old = self.champion
                self.champion = c
                self.challengers.remove(c)
                self.lineage.append({"event": "promote", "id": c["id"], "replaces": old["id"], "label": c["label"],
                                     "change": c["change"], "t": t, **snap})
                log("good", f"EVO: {c['id']} promoted over {old['id']} ({c['change']}): total log-loss "
                            f"{d.mean():+.4f}/window better, {100 * (1 - 2 * q):.1f}% CI [{lo:+.4f}, {hi:+.4f}], n={n}")
                for other in self.challengers:      # remaining challengers now race the new champion
                    self.born[other["id"]] = t
            elif hi < 0 or n >= self.budget:
                self.tested += 1
                self.challengers.remove(c)
                why = "worse than champion" if hi < 0 else "no significant improvement within budget"
                self.lineage.append({"event": "retire", "id": c["id"], "label": c["label"], "change": c["change"],
                                     "t": t, "why": why, **snap})
                log("info", f"EVO: {c['id']} retired ({c['change']}): {why} (Δ {d.mean():+.4f}, n={n})")

    def state(self) -> dict:
        return {"champion": self.champion, "challengers": self.challengers, "lineage": self.lineage,
                "tested": self.tested, "history": self.history, "alpha": self.alpha,
                "min_windows": self.min_windows, "budget": self.budget}
