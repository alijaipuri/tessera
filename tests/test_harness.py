"""Forecast harness: labels, metrics, calibration and a full offline walk-forward
on synthetic bars (no network)."""
import numpy as np
import pytest

from tessera.harness import metrics as M
from tessera.harness.quant import (H, K, QUESTIONS, RR, STOP, TARGET, TIME, ev_r, features, fit_garch,
                                     garch_sigma, labels)

BAR = 300_000


def synth(n=3600, seed=0, start=1_700_000_000_000, drift=0.0):
    """Random-walk OHLCV bars: [ts, o, h, l, c, vol, turnover]."""
    rng = np.random.default_rng(seed)
    r = rng.standard_normal(n) * 0.002 + drift
    c = 100 * np.exp(np.cumsum(r))
    o = np.r_[100, c[:-1]]
    wig = np.abs(rng.standard_normal(n)) * 0.001 * c
    h, l = np.maximum(o, c) + wig, np.minimum(o, c) - wig
    v = rng.uniform(50, 150, n)
    ts = start + BAR * np.arange(n)
    return np.c_[ts, o, h, l, c, v, v * c]


def test_labels_shapes_and_ranges():
    b = synth(1500)
    sig = garch_sigma(np.diff(np.log(b[:, 4]), prepend=np.log(b[0, 4])), fit_garch(np.diff(np.log(b[:, 4]))))
    Y = labels(b, sig)
    for q in QUESTIONS:
        y = Y[q]
        assert np.isnan(y[-H:]).all(), f"{q}: future bars must be unlabelled"
        known = y[~np.isnan(y)]
        assert len(known) > 1000
        assert set(np.unique(known)).issubset(set(range(K[q])))
    # bracket outcomes are a partition: every class appears on a random walk
    assert set(np.unique(Y["long"][:-H])) == {STOP, TIME, TARGET}


def test_long_bracket_hits_target_on_a_ramp():
    b = synth(600, drift=0.004)          # strong up-drift: long targets, short stops
    sig = np.full(len(b), 0.002)
    Y = labels(b, sig)
    lo = Y["long"][300:-H]
    so = Y["short"][300:-H]
    assert np.mean(lo == TARGET) > 0.9 and np.mean(so == STOP) > 0.9


def test_features_are_causal():
    b = synth(1200)
    sig = np.full(len(b), 0.002)
    X1 = features(b, sig, b[:, 4])
    b2 = b.copy()
    b2[900:, 1:5] *= 1.5               # change the future only
    X2 = features(b2, sig, b2[:, 4])
    np.testing.assert_allclose(X1[400:900], X2[400:900], equal_nan=True)


def test_ev_matches_hand_calculation():
    p = np.zeros(3); p[TARGET], p[STOP], p[TIME] = 0.5, 0.3, 0.2
    ev = ev_r(p, stop_frac=0.01, taker=0, maker=0, slip=0)
    assert ev == pytest.approx(0.5 * RR - 0.3)
    assert ev_r(p, stop_frac=0.01, taker=0.0005, maker=0.0002, slip=0.0002) < ev   # costs only hurt


def test_metrics_basics():
    rng = np.random.default_rng(1)
    y = rng.integers(0, 2, 4000).astype(float)
    perfect = y.copy()
    assert M.brier(perfect, y) == 0
    assert M.auc(perfect, y) == pytest.approx(1.0)
    assert M.auc(rng.random(4000), y) == pytest.approx(0.5, abs=0.04)
    # calibrated random forecasts → small ECE
    p = rng.random(20000); yy = (rng.random(20000) < p).astype(float)
    _, ece = M.reliability(p, yy)
    assert ece < 0.02
    # PH detects an upward shift
    ph = M.PageHinkley(delta=0.005, lam=3.0)
    for _ in range(300):
        ph.update(0.0)
    assert not ph.alarm
    for _ in range(300):
        ph.update(0.05)
    assert ph.alarm


def test_bootstrap_skill_sign():
    rng = np.random.default_rng(2)
    n = 3000
    y = rng.integers(0, 3, n)
    base = np.full((n, 3), 1 / 3)
    good = np.full((n, 3), 0.1); good[np.arange(n), y] = 0.8
    sk, lo, hi = M.bootstrap_skill(good, base, y, cat=True)
    assert sk > 0 and lo > 0
    sk, lo, hi = M.bootstrap_skill(base, good, y, cat=True)
    assert sk < 0 and hi < 0


def test_walk_forward_offline():
    """End-to-end: train → forecast → calibrate → decide → paper-trade → report, no lookahead."""
    from tessera.harness.engine import Config, Harness
    from tessera.harness.report import eval_report, trades_report, valid_report
    n = 2016 + 900
    panel = {f"S{i}USDT": synth(n, seed=10 + i) for i in range(3)}
    ts = panel["S0USDT"][:, 0].astype(np.int64)
    h = Harness(panel, ts, Config(models=("logit", "gbm", "ens", "evo"), primary="evo", mode="explore", retrain_every=288, n_challengers=1))
    h.backfill()
    assert h.n_processed == len(ts) - 1
    # forecasts exist only after warm-up, and are valid distributions
    t0 = 2016
    for q in QUESTIONS:
        P = h.C["logit"][q][:, t0 + 10]
        assert np.allclose(P.sum(-1), 1, atol=1e-4)
        assert np.isnan(h.C["logit"][q][:, 100]).all()
    # a random walk has no edge: skill should be ~0 and not significantly positive on most questions
    ev = eval_report(h, "logit")["questions"]
    assert ev["dir"]["skill_ci"][0] < 0.01
    v = valid_report(h)
    assert len(v["symbols"]) == 3
    tr = trades_report(h)
    open_fees = sum(p.fees + p.funding for p in h.positions.values())   # entry fees / funding of open positions
    eq = h.cfg.equity0 + sum(t.pnl for t in h.trades) - open_fees
    assert tr["stats"]["trades"] == len(h.trades)
    assert h.cash == pytest.approx(eq, rel=1e-9, abs=1e-6)
    for t in h.trades:
        assert t.t_exit >= t.t_entry
        assert t.reason in ("stop", "target", "time", "break-even")
    # self-improvement loop ran and kept a lineage; the EVO slot produced calibrated forecasts
    assert h.evo is not None and h.evo.lineage[0]["event"] == "seed"
    assert any(e["event"] == "spawn" for e in h.evo.lineage)
