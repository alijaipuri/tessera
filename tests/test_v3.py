"""Tests for the v3 modules: overfitting statistics, lab accounting, native order book,
venue safety, execution helpers, news scoring and report rounding. All offline."""
import os
import stat

import numpy as np
import pytest

from tessera.lab import stats as S
from tessera.lab.backtest import parse_csv, pnl, signal


# ------------------------------------------------------------------ overfitting statistics
def test_psr_and_dsr_behave():
    rng = np.random.default_rng(0)
    good = rng.normal(0.002, 0.01, 4000)
    noise = rng.normal(0.0, 0.01, 4000)
    assert S.psr(good) > 0.99
    assert 0.05 < S.psr(noise) < 0.95
    # the luck bar rises with the number of trials
    assert S.expected_max_sharpe(100, 0.01) > S.expected_max_sharpe(10, 0.01) > 0
    srs = np.array([S.sharpe(rng.normal(0, 0.01, 4000)) for _ in range(50)])
    d, sr0 = S.dsr(good, srs)
    assert 0 <= d <= 1 and sr0 > 0
    assert S.min_trl(good) < len(good)
    assert S.min_trl(-good) == float("inf")


def test_pbo_noise_vs_signal():
    # under pure noise the in-sample winner is a coin flip out of sample: PBO ≈ 0.5 on average
    p_noise = np.mean([S.pbo_cscv(np.random.default_rng(100 + k).normal(0, 0.01, (800, 16)), S=8)["pbo"] for k in range(40)])
    rng = np.random.default_rng(1)
    sig = rng.normal(0, 0.01, (2000, 16))
    sig[:, 0] += 0.004                             # one genuinely better config
    p_sig = S.pbo_cscv(sig, S=8)["pbo"]
    assert 0.4 < p_noise < 0.62
    assert p_sig < 0.1


def test_backtest_has_no_lookahead_and_charges_costs():
    c = np.array([100.0, 110.0, 99.0, 99.0])
    pos = np.array([1.0, 0.0, 0.0, 0.0])           # decided at close of bar 0 → earns bar 1 only
    net, parts = pnl(pos, c, np.zeros(4), cost_bps=0.0)
    assert net[0] == 0 and net[1] == pytest.approx(0.10) and net[2] == 0
    net2, _ = pnl(pos, c, np.zeros(4), cost_bps=10.0)
    assert net2[1] < net[1]                        # entry cost charged on the bar the position starts
    fund = np.array([0.0, 0.001, 0.0, 0.0])        # settlement during the held bar: longs pay
    net3, _ = pnl(pos, c, fund, cost_bps=0.0)
    assert net3[1] == pytest.approx(0.10 - 0.001)


def test_signals_and_csv():
    rng = np.random.default_rng(2)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 600)))
    for fam, p in (("momentum", {"lookback": 24}), ("breakout", {"window": 48}), ("ma_cross", {"fast": 6, "slow": 48}),
                   ("mean_reversion", {"window": 48, "entry_z": 1.5})):
        s = np.nan_to_num(signal(fam, p, c, c * 1.001, c * 0.999, np.zeros(600)))
        assert np.all(np.abs(s) <= 1) and np.any(s != 0)
    ts = np.arange(5) * 3_600_000 + 1_700_000_000_000
    pos = parse_csv("1700000000000,1\n2023-11-14T23:13:20+00:00,-0.5\nbad,line\n", ts)   # ms, then ISO one hour later
    assert pos[0] == 1 and np.all(pos[1:] == -0.5)                                       # forward-filled, bad line skipped


# ------------------------------------------------------------------ native order book
def test_native_book_matches_python():
    pytest.importorskip("ctypes")
    try:
        from tessera.native import NativeBook, benchmark
    except Exception as e:  # pragma: no cover
        pytest.skip(f"native build unavailable: {e}")
    b = NativeBook(base_px=1000, n_levels=1000, capacity=1024)
    b.add(1, 0, 1500, 10); b.add(2, 0, 1501, 5); b.add(3, 1, 1503, 7); b.add(4, 1, 1503, 3)
    assert b.best(0) == 1501 and b.best(1) == 1503
    assert b.level_qty(1, 1503) == 10
    assert b.market(0, 8) == 8                    # buy sweeps the ask FIFO: order 3 fully (7), order 4 partly (1)
    assert b.level_qty(1, 1503) == 2
    assert b.cancel(2) == 5 and b.best(0) == 1500
    assert b.execute(4, 2) == 2 and b.best(1) == -1
    assert b.cancel(999) == -1
    r = benchmark(20_000)
    assert r["final_bbo_agrees"] and r["cpp"]["p50"] > 0


# ------------------------------------------------------------------ venue safety
def test_broker_allowlist_and_signing(tmp_path, monkeypatch):
    import hashlib
    import hmac

    from tessera.broker import bybit as B
    with pytest.raises(B.VenueError):
        B.BybitClient("mainnet")
    assert set(B.ALLOWED.values()) == {"https://api-demo.bybit.com", "https://api-testnet.bybit.com"}
    c = B.BybitClient("demo", key="k", secret="s")
    ref = hmac.new(b"s", b"1k5000a=1", hashlib.sha256).hexdigest()
    assert c._sign("1", "a=1") == ref
    env = tmp_path / ".env"
    B.save_env({"BYBIT_DEMO_KEY": "abcd1234", "BYBIT_DEMO_SECRET": "x"}, str(env))
    assert stat.S_IMODE(os.stat(env).st_mode) == 0o600
    assert B.load_env(str(env))["BYBIT_DEMO_KEY"] == "abcd1234"
    with pytest.raises(B.VenueError):
        B.BybitClient("testnet", key="", secret="")._req("GET", "/v5/account/wallet-balance")


def test_executor_rounding():
    from tessera.broker.executor import _round_step
    assert _round_step(0.01234, 0.001) == 0.012
    assert _round_step(101.26, 0.1, "up") == 101.3
    assert _round_step(101.24, 0.1, "round") == 101.2


# ------------------------------------------------------------------ execution helpers, news, report
def test_book_walk():
    from tessera.lab.execution import walk
    asks = [(100.0, 1.0), (101.0, 2.0)]
    avg, filled = walk(asks, 2.0, 1)
    assert filled == 2.0 and avg == pytest.approx(100.5)
    avg, filled = walk(asks, 5.0, 1)
    assert filled == 3.0


def test_news_sentiment():
    from tessera.harness.news import sentiment
    assert sentiment("Bitcoin surges to record high as ETF inflows jump") > 0
    assert sentiment("Exchange hacked, prices crash amid liquidations") < 0
    assert sentiment("Here's what happened today") == 0


def test_report_rounding_keeps_small_numbers():
    from tessera.harness.report import _f
    assert _f(1e-6) == 1e-6
    assert _f(0.123456) == 0.1235
    assert _f(float("nan")) is None
