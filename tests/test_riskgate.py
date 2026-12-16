"""Pre-trade risk gateway: every check can reject on its own, breaches trip the kill switch."""
from tessera.riskgate import Gateway


def ctx(**kw):
    c = {"killed": False, "universe": {"BTCUSDT", "ETHUSDT"}, "quote": {"bid": 99.9, "ask": 100.1}, "quote_age_s": 2.0,
         "equity": 10_000.0, "gross_notional": 0.0, "day_pnl": 0.0, "day_start_equity": 10_000.0}
    c.update(kw)
    return c


def order(**kw):
    o = {"symbol": "BTCUSDT", "side": 1, "qty": 50.0, "price": 100.05, "t_ms": 1_000_000}
    o.update(kw)
    return o


def test_clean_order_passes(tmp_path):
    g = Gateway(str(tmp_path / "g.json"))
    r = g.check(order(), ctx())
    assert r["ok"] and not r["failed"] and r["latency_us"] < 5_000


def test_each_check_rejects(tmp_path):
    g = Gateway(str(tmp_path / "g.json"))
    cases = {
        "kill switch": (order(), ctx(killed=True)),
        "symbol allowlist": (order(symbol="DOGEUSDT"), ctx()),
        "size": (order(qty=0.0), ctx()),
        "market data fresh": (order(), ctx(quote_age_s=120)),
        "price collar": (order(price=102.0), ctx()),
        "fat finger": (order(qty=300.0), ctx()),
        "gross exposure": (order(), ctx(gross_notional=29_000)),
        "daily loss": (order(), ctx(day_pnl=-400.0)),
    }
    for name, (o, c) in cases.items():
        r = g.check(o, c, dry_run=True)
        assert not r["ok"] and name in r["failed"], (name, r["failed"])


def test_throttle_and_duplicates(tmp_path):
    g = Gateway(str(tmp_path / "g.json"))
    g.update({"max_orders_per_min": 2, "dup_window_s": 30}, save=False)
    assert g.check(order(t_ms=0), ctx())["ok"]
    assert "duplicate order" in g.check(order(t_ms=5_000), ctx())["failed"]
    assert g.check(order(symbol="ETHUSDT", t_ms=6_000), ctx())["ok"]
    assert "order throttle" in g.check(order(side=-1, t_ms=7_000), ctx())["failed"]
    assert g.check(order(side=-1, t_ms=70_000), ctx())["ok"]                # a minute later
    assert g.status()["counts"]["rejected"] == 2


def test_breach_trips_kill_and_limits_persist(tmp_path):
    hit = []
    p = str(tmp_path / "g.json")
    g = Gateway(p, on_breach=hit.append)
    g.check(order(), ctx(day_pnl=-500.0))
    assert hit
    g.update({"max_order_notional": 1234, "enabled": False})
    assert Gateway(p).lim.max_order_notional == 1234 and Gateway(p).lim.enabled is False
    r = g.check(order(qty=300.0), ctx(), dry_run=True)
    assert r["ok"] and "fat finger" in r["failed"] and r["enforced"] is False     # monitor-only mode


def test_dry_run_changes_nothing(tmp_path):
    g = Gateway(str(tmp_path / "g.json"))
    g.check(order(), ctx(), dry_run=True)
    assert g.status()["counts"]["checked"] == 0 and not g.sent


def test_policy_roles():
    from tessera.auth import required_role
    assert required_role("POST", "/api/x/gateway") == "admin"
    assert required_role("POST", "/api/x/gateway/test") == "member"
    assert required_role("GET", "/api/x/gateway") == "viewer"
