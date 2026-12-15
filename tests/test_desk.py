"""Forecast ledger integrity and alert-destination safety."""
import json
from types import SimpleNamespace

import numpy as np

from tessera.alerts import Alerts, _host_ok
from tessera.harness import ledger as L
from tessera.harness.quant import K, QUESTIONS


def _fake_harness(n=5):
    syms = ["BTCUSDT", "ETHUSDT"]
    C = {"logit": {q: np.random.default_rng(0).dirichlet(np.ones(K[q]), size=(2, n)).astype(np.float32) for q in QUESTIONS}}
    return SimpleNamespace(syms=syms, ts=np.arange(n, dtype=np.int64) * 300_000 + 1_700_000_000_000,
                           cfg=SimpleNamespace(models=("logit",), primary="logit"), evo=None, C=C)


def test_ledger_chain_detects_edits(tmp_path):
    p = str(tmp_path / "ledger.jsonl")
    lg = L.Ledger(p)
    h = _fake_harness()
    assert lg.append_bars(h, 0, 3) == 3
    assert lg.append_bars(h, 0, 5) == 2            # already-written bars are skipped
    assert L.verify(p) == {"ok": True, "blocks": 5, "head": lg.head}
    assert L.Ledger(p).head == lg.head             # reopening resumes the chain
    lines = open(p).read().splitlines()
    b = json.loads(lines[2]); b["f"]["BTCUSDT"]["logit"]["dir"][0] = 0.99
    open(p, "w").write("\n".join(lines[:2] + [json.dumps(b)] + lines[3:]) + "\n")
    v = L.verify(p)
    assert not v["ok"] and v["bad_block"] == 2 and "edited" in v["why"]
    open(p, "w").write("\n".join(lines[:2] + lines[3:]) + "\n")      # delete a block
    assert not L.verify(p)["ok"]


def test_alert_destinations_allowlisted():
    assert _host_ok("https://discord.com/api/webhooks/1/abc")
    assert _host_ok("https://hooks.slack.com/services/x")
    assert not _host_ok("http://discord.com/api/webhooks/1/abc")       # plain http
    assert not _host_ok("https://evil.example.com/hook")
    assert not _host_ok("https://discord.com.evil.example/hook")


def test_alert_ingest_only_new_events():
    a = Alerts()
    h = SimpleNamespace(events=[{"t": 1, "level": "trade", "text": "old"}])
    assert a.ingest_harness(h, push=False) == 0                         # history is not replayed
    h.events += [{"t": 2, "level": "trade", "text": "OPEN LONG BTC"}, {"t": 3, "level": "info", "text": "routine"}]
    a.ingest_harness(h, push=False)
    texts = [x["text"] for x in a.inbox]
    assert texts == ["OPEN LONG BTC"]                                   # routine info is filtered out
