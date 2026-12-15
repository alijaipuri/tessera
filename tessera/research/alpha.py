"""
Short-horizon alpha research on an ITCH feed.

Pipeline
  1. Replay ITCH, reconstruct the book, sample the state on a fixed 100 ms grid
     (state is taken *before* the first event past each grid point: no lookahead).
  2. Microstructure features: L1 / L5 imbalance, microprice deviation, order-flow
     imbalance (Cont-Kukanov-Stoikov) over 100 ms / 1 s, trade-flow imbalance,
     short-term return and realised volatility, spread.
  3. Targets: mid-price change in ticks over 100 ms ... 5 s.
  4. Walk-forward evaluation (expanding window, embargo = longest horizon) of a
     Ridge regression and a gradient-boosted tree model. Report out-of-sample
     R², information coefficient (IC), rank IC, hit rate, and the economically
     relevant number: hit rate when |forecast| exceeds half the spread.
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from ..itch import ItchReplayer

HORIZONS_S = (0.1, 0.5, 1.0, 2.0, 5.0)
FEATURES = ["spread", "imb_l1", "imb_l5", "micro_dev", "ofi_100ms", "ofi_1s",
            "tfi_1s", "ret_1s", "rv_5s"]


class _Sampler:
    def __init__(self, sample_ms: int, tick: int, lot: int, locate: int | None):
        self.step = sample_ms * 1_000_000
        self.tick, self.lot = tick, lot
        self.locate = locate
        self.next = None
        self.prev = None
        self.ofi_cum = 0.0
        self.flow_signed = 0.0
        self.flow_total = 0.0
        self.state = None
        self.rows: list = []

    def __call__(self, ts, locate, book, mt, trade):
        if self.locate is None:
            self.locate = locate
        elif locate != self.locate:
            return
        if self.next is None:
            self.next = (ts // self.step + 1) * self.step
        # emit grid samples using the state *before* this event
        while ts >= self.next and self.state is not None:
            self.rows.append((self.next,) + self.state)
            self.next += self.step
        bp, bq, ap, aq = book.bbo()
        if bp is None or ap is None:
            return
        lot = self.lot
        bq, aq = bq / lot, aq / lot
        if self.prev is not None:
            pb, pbq, pa, paq = self.prev
            self.ofi_cum += ((bq if bp >= pb else 0) - (pbq if bp <= pb else 0)
                             - (aq if ap <= pa else 0) + (paq if ap >= pa else 0))
        self.prev = (bp, bq, ap, aq)
        if trade is not None:
            self.flow_signed += trade[0] * trade[2] / lot
            self.flow_total += trade[2] / lot
        bids, asks = book.depth(5)
        b5 = sum(q for _, q, _ in bids) / lot
        a5 = sum(q for _, q, _ in asks) / lot
        mid = (bp + ap) / 2 / self.tick
        micro = (bp * aq + ap * bq) / (bq + aq) / self.tick
        self.state = (mid, (ap - bp) / self.tick, (bq - aq) / (bq + aq),
                      (b5 - a5) / (b5 + a5), micro - mid, (bq + aq) / 2,
                      self.ofi_cum, self.flow_signed, self.flow_total)


def build_dataset(itch_path: str, symbol: str | None = None, sample_ms: int = 100,
                  tick: int = 100, lot: int = 100) -> pd.DataFrame:
    rep = ItchReplayer(symbols=[symbol] if symbol else None)
    sampler = _Sampler(sample_ms, tick, lot, None)
    rep.callback = sampler
    rep.run(itch_path)
    cols = ["ts", "mid", "spread", "imb_l1", "imb_l5", "micro_dev", "depth1",
            "ofi_cum", "flow_signed", "flow_total"]
    df = pd.DataFrame(sampler.rows, columns=cols)
    n1s = int(round(1000 / sample_ms))
    depth_norm = df["depth1"].rolling(50 * n1s, min_periods=1).mean()
    df["ofi_100ms"] = df["ofi_cum"].diff(1) / depth_norm
    df["ofi_1s"] = df["ofi_cum"].diff(n1s) / depth_norm
    fs, ft = df["flow_signed"].diff(n1s), df["flow_total"].diff(n1s)
    df["tfi_1s"] = np.where(ft > 0, fs / ft.replace(0, np.nan), 0.0)
    df["ret_1s"] = df["mid"].diff(n1s)
    df["rv_5s"] = df["mid"].diff().rolling(5 * n1s).std()
    for h in HORIZONS_S:
        k = max(1, int(round(h * 1000 / sample_ms)))
        df[f"y_{h}s"] = df["mid"].shift(-k) - df["mid"]
    return df.dropna().reset_index(drop=True)


def _ic(a, b) -> float:
    if np.std(a) == 0 or np.std(b) == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def _rank_ic(a, b) -> float:
    return _ic(pd.Series(a).rank().values, pd.Series(b).rank().values)


def walk_forward(df: pd.DataFrame, n_folds: int = 5, sample_ms: int = 100, seed: int = 0) -> dict:
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    X = df[FEATURES].values
    n = len(df)
    embargo = int(max(HORIZONS_S) * 1000 / sample_ms) + 1
    edges = np.linspace(0, n, n_folds + 2).astype(int)
    models = {
        "ridge": lambda: make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
        "gbm": lambda: HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05,
                                                     max_leaf_nodes=31, random_state=seed),
    }
    results = {}
    oos_store = {}
    for h in HORIZONS_S:
        y = df[f"y_{h}s"].values
        res_h = {}
        for name, make in models.items():
            preds, trues, spreads = [], [], []
            for i in range(1, n_folds + 1):
                tr_end, te_start, te_end = edges[i] - embargo, edges[i], edges[i + 1]
                if tr_end <= 100:
                    continue
                m = make()
                m.fit(X[:tr_end], y[:tr_end])
                preds.append(m.predict(X[te_start:te_end]))
                trues.append(y[te_start:te_end])
                spreads.append(df["spread"].values[te_start:te_end])
            p, t, sp = np.concatenate(preds), np.concatenate(trues), np.concatenate(spreads)
            nz = t != 0
            big = np.abs(p) > sp / 2
            res_h[name] = {
                "r2_oos": float(1 - np.sum((t - p) ** 2) / np.sum((t - t.mean()) ** 2)),
                "ic": _ic(p, t),
                "rank_ic": _rank_ic(p, t),
                "hit_rate": float(np.mean(np.sign(p[nz]) == np.sign(t[nz]))) if nz.any() else 0.0,
                "tradeable_frac": float(big.mean()),
                "tradeable_hit_rate": float(np.mean(np.sign(p[big & nz]) == np.sign(t[big & nz]))) if (big & nz).any() else 0.0,
                "n_oos": int(len(p)),
            }
            oos_store[(h, name)] = (p, t)
        results[f"{h}s"] = res_h

    # univariate feature ICs
    feat_ic = {f: {f"{h}s": _ic(df[f].values, df[f"y_{h}s"].values) for h in HORIZONS_S} for f in FEATURES}

    # decile analysis for 1 s ridge forecasts
    p, t = oos_store[(1.0, "ridge")]
    q = pd.qcut(pd.Series(p).rank(method="first"), 10, labels=False)
    deciles = pd.DataFrame({"q": q, "p": p, "t": t}).groupby("q").agg(pred=("p", "mean"), real=("t", "mean"))

    # full-sample ridge coefficients (standardised) for interpretation
    m = models["ridge"]()
    m.fit(X, df["y_1.0s"].values)
    coefs = dict(zip(FEATURES, (float(c) for c in m[-1].coef_)))

    return {
        "n_samples": int(n), "sample_ms": sample_ms, "folds": n_folds, "embargo_samples": embargo,
        "features": FEATURES, "horizons_s": list(HORIZONS_S),
        "models": results, "feature_ic": feat_ic,
        "deciles_1s": {"pred": deciles["pred"].round(4).tolist(), "real": deciles["real"].round(4).tolist()},
        "ridge_coefs_1s": coefs,
        "mean_spread_ticks": float(df["spread"].mean()),
    }


def run_research(itch_path: str, out_dir: str = "reports", symbol: str | None = None) -> dict:
    df = build_dataset(itch_path, symbol)
    rep = walk_forward(df)
    rep["source"] = os.path.basename(itch_path)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "research.json"), "w") as f:
        json.dump(rep, f, indent=2)
    _plot(rep, out_dir)
    return rep


def _plot(rep: dict, out_dir: str) -> None:
    from ..viz import COLORS, style
    plt = style()
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.6))
    hs = rep["horizons_s"]
    ax = axes[0]
    for i, (name, c) in enumerate((("ridge", COLORS[0]), ("gbm", COLORS[1]))):
        ics = [rep["models"][f"{h}s"][name]["ic"] for h in hs]
        ax.plot(range(len(hs)), ics, marker="o", color=c, lw=2, label=name)
    ax.set_xticks(range(len(hs)), [f"{h}s" for h in hs])
    ax.set_title("Out-of-sample IC by horizon")
    ax.legend(frameon=False)
    ax = axes[1]
    feats = rep["features"]
    vals = [rep["feature_ic"][f]["1.0s"] for f in feats]
    ax.barh(feats, vals, color=[COLORS[0] if v >= 0 else COLORS[1] for v in vals], height=0.6)
    ax.axvline(0, color="#3a4560", lw=1)
    ax.set_title("Univariate IC, 1s horizon")
    ax = axes[2]
    d = rep["deciles_1s"]
    ax.bar(range(1, 11), d["real"], color=COLORS[0], width=0.7)
    ax.set_xticks(range(1, 11))
    ax.set_title("Realised 1s move by forecast decile (ticks)")
    ax.axhline(0, color="#3a4560", lw=1)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "research.png"), dpi=130)
    plt.close(fig)
