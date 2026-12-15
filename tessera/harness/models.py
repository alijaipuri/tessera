"""
Fast classification models that answer every question, plus base-rate calibration.

A model is described by a *spec* (kind, hyper-parameters, feature groups, training
window), so the evolution loop (`evolve.py`) can propose variants and the same code
trains them all.

Mirror symmetry: each model is trained on the market *and* its price-inverted
mirror (signed features negated, labels swapped), and at prediction time the answer
on x is averaged with the mirrored answer on mirror(x). That cancels any constant
directional lean; the gap between the two is reported as a consistency probe.
"""
from __future__ import annotations

import warnings

import numpy as np

from .quant import FEATURE_GROUPS, FEATURES_ALL, K, MIRROR_ALL, QUESTIONS, BASE_GROUPS, mirror_labels

MODEL_NAMES = {"logit": "LOGIT · logistic regression", "gbm": "GBM · gradient-boosted trees",
               "ens": "ENS · calibrated ensemble (logit + gbm + base rates)",
               "evo": "EVO · self-improving champion (evolved)"}

BASELINE_SPECS = {
    "logit": {"id": "logit", "kind": "logit", "params": {"C": 0.2}, "groups": BASE_GROUPS, "window_days": None},
    "gbm": {"id": "gbm", "kind": "gbm", "params": {"lr": 0.05, "leaves": 15, "iters": 120, "min_leaf": 300},
            "groups": BASE_GROUPS, "window_days": None},
}


def spec_cols(spec) -> np.ndarray:
    names = [f for g in spec["groups"] for f in FEATURE_GROUPS[g]]
    return np.array([FEATURES_ALL.index(f) for f in FEATURES_ALL if f in names])


def spec_label(spec) -> str:
    p = spec["params"]
    hp = {"logit": lambda: f"C={p['C']:g}",
          "gbm": lambda: f"lr={p['lr']:g} leaves={p['leaves']} iters={p['iters']} minleaf={p['min_leaf']}",
          "et": lambda: f"trees={p['trees']} minleaf={p['min_leaf']}"}[spec["kind"]]()
    extra = [g for g in spec["groups"] if g not in BASE_GROUPS]
    dropped = [g for g in BASE_GROUPS if g not in spec["groups"]]
    feat = ("+" + "+".join(extra) if extra else "") + ("−" + "−".join(dropped) if dropped else "")
    win = f" · {spec['window_days']}d window" if spec.get("window_days") else ""
    return f"{spec['kind'].upper()} {hp}{' · ' + feat if feat else ''}{win}"


def _make(spec):
    from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    p = spec["params"]
    if spec["kind"] == "logit":
        return make_pipeline(StandardScaler(), LogisticRegression(C=p["C"], max_iter=400))
    if spec["kind"] == "gbm":
        return HistGradientBoostingClassifier(max_iter=p["iters"], learning_rate=p["lr"], max_leaf_nodes=p["leaves"],
                                              min_samples_leaf=p["min_leaf"], l2_regularization=1.0, random_state=0)
    if spec["kind"] == "et":
        return ExtraTreesClassifier(n_estimators=p["trees"], min_samples_leaf=p["min_leaf"], max_features="sqrt",
                                    n_jobs=-1, random_state=0)
    raise ValueError(spec["kind"])


class QuestionModels:
    def __init__(self, spec):
        if isinstance(spec, str):
            spec = BASELINE_SPECS[spec]
        self.spec = spec
        self.kind = spec["kind"]
        self.cols = spec_cols(spec)
        self.mirror = MIRROR_ALL[self.cols]
        self.models: dict = {}
        self.n_train = 0

    def fit(self, X: np.ndarray, Y: dict, max_rows: int = 70_000) -> "QuestionModels":
        X = X[:, self.cols]
        ok = np.isfinite(X).all(1)
        for q in QUESTIONS:
            ok &= np.isfinite(Y[q])
        X, Y = X[ok], {q: Y[q][ok] for q in QUESTIONS}
        if len(X) > max_rows:                      # keep the most recent rows
            X, Y = X[-max_rows:], {q: v[-max_rows:] for q, v in Y.items()}
        Ym = mirror_labels(Y)
        X2 = np.vstack([X, X * self.mirror])
        self.n_train = len(X)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for q in QUESTIONS:
                y2 = np.concatenate([Y[q], Ym[q]]).astype(int)
                m = _make(self.spec)
                m.fit(X2, y2)
                self.models[q] = m
        return self

    def _proba(self, q: str, X: np.ndarray) -> np.ndarray:
        m = self.models[q]
        out = np.zeros((len(X), K[q]))
        out[:, m.classes_.astype(int)] = m.predict_proba(X)
        return out

    def predict(self, X: np.ndarray) -> tuple[dict, np.ndarray]:
        """Mirror-averaged class probabilities per question (n, K), and the mirror-consistency gap."""
        X = X[:, self.cols]
        n = len(X)
        out = {q: np.full((n, K[q]), np.nan) for q in QUESTIONS}
        gap = np.full(n, np.nan)
        ok = np.isfinite(X).all(1)
        if not ok.any():
            return out, gap
        Xa, Xm = X[ok], X[ok] * self.mirror
        p = {q: self._proba(q, Xa) for q in QUESTIONS}
        pm = {q: self._proba(q, Xm) for q in QUESTIONS}
        out["dir"][ok] = (p["dir"] + pm["dir"][:, ::-1]) / 2          # up on mirror = down here
        out["long"][ok] = (p["long"] + pm["short"]) / 2
        out["short"][ok] = (p["short"] + pm["long"]) / 2
        out["big"][ok] = (p["big"] + pm["big"]) / 2
        out["revert"][ok] = (p["revert"] + pm["revert"]) / 2
        out["dist"][ok] = (p["dist"] + pm["dist"][:, ::-1]) / 2
        gap[ok] = np.abs(p["dir"][:, 1] - pm["dir"][:, 0])
        return out, gap

    def importance(self, X, Y, n_rows=6000, seed=0) -> dict:
        """Permutation importance per feature group (mean log-loss increase over questions) on recent rows."""
        rng = np.random.default_rng(seed)
        Xs = X[-n_rows:].copy()
        ok = np.isfinite(Xs[:, self.cols]).all(1)
        for q in QUESTIONS:
            ok &= np.isfinite(Y[q][-n_rows:])
        Xs = Xs[ok]
        Ys = {q: Y[q][-n_rows:][ok].astype(int) for q in QUESTIONS}
        if len(Xs) < 200:
            return {}

        def total_ll(Xv):
            P, _ = self.predict(Xv)
            return sum(-np.mean(np.log(np.clip(P[q][np.arange(len(Xv)), Ys[q]], 1e-6, 1))) for q in QUESTIONS)
        base = total_ll(Xs)
        out = {}
        for g in self.spec["groups"]:
            Xp = Xs.copy()
            for f in FEATURE_GROUPS[g]:
                j = FEATURES_ALL.index(f)
                Xp[:, j] = Xp[rng.permutation(len(Xp)), j]
            out[g] = float(total_ll(Xp) - base)
        return out


# ------------------------------------------------------------------ calibration
W_GRID = np.linspace(0, 1, 21)


def _ll(P, y):
    return -np.mean(np.log(np.clip(P[np.arange(len(y)), y.astype(int)], 1e-6, 1)))


def fit_weight(pm, pb, y) -> float:
    """w minimising log loss of w·model + (1-w)·base on labelled windows."""
    best, bw = np.inf, 0.5
    for w in W_GRID:
        ll = _ll(w * pm + (1 - w) * pb, y)
        if ll < best - 1e-9:
            best, bw = ll, float(w)
    return bw


def fit_simplex(sources: list, pb, y, step=0.1) -> list:
    """Weights w_i ≥ 0, Σw_i ≤ 1 for Σ w_i·source_i + (1-Σw_i)·base, by grid search on log loss."""
    grid = np.arange(0, 1 + 1e-9, step)
    best, bw = np.inf, [0.0] * len(sources)
    if len(sources) == 2:
        for a in grid:
            for b in grid:
                if a + b > 1 + 1e-9:
                    continue
                ll = _ll(a * sources[0] + b * sources[1] + (1 - a - b) * pb, y)
                if ll < best - 1e-9:
                    best, bw = ll, [float(a), float(b)]
        return bw
    return [fit_weight(sources[0], pb, y)]


def blend(pm, pb, w):
    return w * pm + (1 - w) * pb
