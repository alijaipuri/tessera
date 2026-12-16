"""Options maths: Black-76, implied vol, SVI fit, arbitrage conditions, density."""
import math

import numpy as np

trapz = getattr(np, "trapezoid", None) or np.trapz

from tessera import options as O


def test_put_call_parity_and_iv_roundtrip():
    F, K, T, s = 44_000.0, 47_000.0, 30 / 365, 0.65
    c, p = float(O.black(F, K, T, s, 1)), float(O.black(F, K, T, s, -1))
    assert abs((c - p) - (F - K)) < 1e-6                       # undiscounted parity
    for cp, px in ((1, c), (-1, p)):
        assert abs(O.implied_vol(px, F, K, T, cp) - s) < 1e-6
    assert O.implied_vol(F - K - 1 if F > K else 0.0, F, K, T, 1) is None   # below intrinsic: no vol


def test_greeks_match_finite_differences():
    F, K, T, s = 44_000.0, 42_000.0, 0.1, 0.7
    g = O.greeks(F, K, T, s, 1)
    h = 1.0
    d_fd = (float(O.black(F + h, K, T, s, 1)) - float(O.black(F - h, K, T, s, 1))) / (2 * h)
    g_fd = (float(O.black(F + h, K, T, s, 1)) - 2 * float(O.black(F, K, T, s, 1)) + float(O.black(F - h, K, T, s, 1))) / h ** 2
    v_fd = (float(O.black(F, K, T, s + 0.005, 1)) - float(O.black(F, K, T, s - 0.005, 1))) / 1.0
    assert abs(g["delta"] - d_fd) < 1e-5 and abs(g["gamma"] - g_fd) / g_fd < 1e-3 and abs(g["vega"] - v_fd) / v_fd < 1e-3


def test_svi_fit_recovers_a_known_smile():
    true = [0.01, 0.08, -0.4, 0.02, 0.15]
    T = 0.25
    k = np.linspace(-0.6, 0.5, 30)
    iv = np.sqrt(O.svi_w(true, k) / T)
    p, rmse = O.fit_svi(k, iv, T)
    assert rmse < 1e-3
    assert np.max(np.abs(np.sqrt(O.svi_w(p, k) / T) - iv)) < 2e-3


def test_durrleman_flags_the_textbook_arbitrage():
    # Gatheral & Jacquier (2014): these raw-SVI parameters admit butterfly arbitrage.
    bad = [-0.0410, 0.1331, 0.3060, 0.3586, 0.4153]
    assert np.min(O.svi_g(bad, np.linspace(-1.5, 1.5, 301))) < 0
    good = [0.04, 0.1, -0.3, 0.0, 0.2]
    assert np.min(O.svi_g(good, np.linspace(-1.5, 1.5, 301))) > 0


def test_density_integrates_to_one_and_prices_the_forward():
    p, T, F = [0.01, 0.08, -0.4, 0.02, 0.15], 0.25, 44_000.0
    k = np.linspace(-4, 4, 8001)
    d = O.svi_density(p, k)
    assert abs(trapz(d, k) - 1) < 2e-3
    assert abs(trapz(d * F * np.exp(k), k) / F - 1) < 5e-3       # martingale: E[S_T] = F


def test_25_delta_strikes_have_25_delta():
    p, T = [0.01, 0.08, -0.4, 0.02, 0.15], 0.25
    for d in (0.25, -0.25):
        k = O.k_for_delta(p, T, d)
        s = math.sqrt(O.svi_w(p, k) / T)
        assert abs(O.greeks(1.0, math.exp(k), T, s, 1 if d > 0 else -1)["delta"] - d) < 1e-6


def test_surface_from_a_synthetic_chain_is_arbitrage_free():
    now = 1_800_000_000.0
    rows = []
    for days, (a, b) in ((7, (0.002, 0.03)), (30, (0.01, 0.06))):
        T, F = days / 365, 44_000.0
        for K in np.arange(30_000, 62_000, 1_000.0):
            s = math.sqrt(O.svi_w([a, b, -0.3, 0.0, 0.2], math.log(K / F)) / T)
            for cp in (1, -1):
                px = float(O.black(F, K, T, s, cp))
                rows.append({"name": f"{K}{cp}", "exp": now + days * 86400, "K": float(K), "cp": cp, "F": F,
                             "bid": px * 0.98, "ask": px * 1.02 + 1, "mark": px, "mark_iv": s, "oi": 10.0, "vol24": 0})
    surf = O.surface("BTC", now=now, data=("synthetic", rows, 44_000.0), rv={"rv_30d": 0.5})
    a, b = surf["slices"]
    assert a["butterfly_ok"] and b["butterfly_ok"] and b["calendar_ok"]
    assert a["parity"]["crossings"] == 0 and a["static"]["call_spreads"] == 0 and a["static"]["butterflies"] == 0
    sm = O.smile(surf, b["exp"])
    assert 0.3 < O.prob_above(sm, 44_000.0) < 0.7
