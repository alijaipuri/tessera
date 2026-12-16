"""OKX adapter: same shapes and units as the Bybit functions (offline: the HTTP layer is stubbed)."""
import numpy as np

from tessera.harness import okx

SPECS = [{"instId": "BTC-USDT-SWAP", "settleCcy": "USDT", "ctVal": "0.01", "tickSz": "0.1", "lotSz": "0.01", "minSz": "0.01"}]


def stub(monkeypatch, table):
    okx._specs.update(t=0.0, d={})
    okx._aux.update(t=0.0)

    def fake(path, params=None, retries=3):
        return table[path](params or {})
    monkeypatch.setattr(okx, "_get", fake)


def test_symbol_mapping():
    assert okx.inst("BTCUSDT") == "BTC-USDT-SWAP"
    assert okx.sym("XAU-USDT-SWAP") == "XAUUSDT"


def test_klines_ascending_bybit_columns(monkeypatch):
    # OKX: newest first, [ts, o, h, l, c, vol(contracts), volCcy(base), volCcyQuote(USDT), confirm]
    rows = [[str(1000 + 300_000 * i), "1", "2", "0.5", "1.5", "99", str(i), str(10 * i), "1"] for i in (2, 1, 0)]
    stub(monkeypatch, {"/market/candles": lambda p: rows, "/public/instruments": lambda p: SPECS})
    k = okx.klines("BTCUSDT", "5", 3)
    assert k.shape == (3, 7)
    assert np.all(np.diff(k[:, 0]) == 300_000)                  # ascending 5-minute bars
    assert list(k[-1, 5:]) == [2.0, 20.0]                       # volume in base, turnover in USDT


def test_book_and_trades_in_base_units(monkeypatch):
    stub(monkeypatch, {
        "/public/instruments": lambda p: SPECS,
        "/market/books": lambda p: [{"bids": [["100", "50", "0", "1"]], "asks": [["101", "20", "0", "1"]], "ts": "1"}],
        "/market/trades": lambda p: [{"ts": "5", "px": "100", "sz": "300", "side": "sell"}],
    })
    b = okx.orderbook("BTCUSDT", 5)
    assert b["bids"] == [[100.0, 0.5]] and b["asks"] == [[101.0, 0.2]]   # 50 contracts x 0.01 BTC
    t = okx.recent_trades("BTCUSDT", 1)[0]
    assert t["qty"] == 3.0 and t["side"] == -1


def test_tickers_shape(monkeypatch):
    stub(monkeypatch, {
        "/public/instruments": lambda p: SPECS,
        "/market/tickers": lambda p: [{"instId": "BTC-USDT-SWAP", "last": "110", "open24h": "100", "bidPx": "109.9",
                                       "askPx": "110.1", "high24h": "111", "low24h": "99", "volCcy24h": "10",
                                       "bidSz": "1", "askSz": "1"},
                                      {"instId": "BTC-USD-SWAP", "last": "1"}],
        "/public/funding-rate": lambda p: [{"instId": "BTC-USDT-SWAP", "fundingRate": "0.0001"}],
        "/public/open-interest": lambda p: [{"instId": "BTC-USDT-SWAP", "oiUsd": "5e8"}],
        "/public/mark-price": lambda p: [{"instId": "BTC-USDT-SWAP", "markPx": "110.05"}],
    })
    t = okx.tickers()
    assert set(t) == {"BTCUSDT"}                                # inverse swaps are skipped
    x = t["BTCUSDT"]
    assert abs(x["chg24"] - 0.10) < 1e-12 and x["turnover24"] == 1100.0
    assert x["funding"] == 0.0001 and x["oi_value"] == 5e8 and x["mark"] == 110.05
