from tessera.itch import MSG, ItchReplayer, ItchWriter, decode, iter_raw
from tessera.itch.protocol import EXPECTED_SIZES
from tessera.sim import LatencyConfig, MarketConfig, MarketSimulator
from tessera.strategy import GLFTMarketMaker, MMParams


def test_message_sizes_match_spec():
    for t, st in MSG.items():
        assert st.size == EXPECTED_SIZES[t], t


def test_roundtrip(tmp_path):
    w = ItchWriter()
    ts = 34_200_000_000_123
    w.stock_directory(ts, 7, "ABCD")
    w.add(ts, 7, 42, 1, 300, b"ABCD    ", 501_200)
    w.executed(ts + 1, 7, 42, 100, 9)
    w.replace(ts + 2, 7, 42, 43, 150, 501_300)
    path = w.save(str(tmp_path / "x.itch"))
    msgs = [decode(p) for p in iter_raw(path)]
    assert msgs[1][:3] == (b"A", 7, ts) and msgs[1][3:] == (42, b"B", 300, b"ABCD    ", 501_200)
    assert msgs[2][3:] == (42, 100, 9)
    r = ItchReplayer().run(path)
    b = r.book_for("ABCD")
    assert b.bbo() == (501_300, 150, None, 0)


def test_simulated_feed_reconstructs_exchange_book(tmp_path):
    sim = MarketSimulator(MarketConfig(seed=3), strategy=GLFTMarketMaker(MMParams()), record_itch=True)
    sim.run_for(60)
    path = sim.close(str(tmp_path / "s.itch"))
    r = ItchReplayer().run(path)
    assert r.book_for("QNTM").snapshot() == sim.book.snapshot()


def test_simulation_invariants():
    sim = MarketSimulator(MarketConfig(seed=5), strategy=GLFTMarketMaker(MMParams()),
                          latency=LatencyConfig(10, 10))
    for _ in range(30):
        sim.run_for(2)
        assert not sim.book.is_crossed()
    acct = sim.account
    assert acct.position == acct.buy_volume - acct.sell_volume
    assert acct.n_fills > 0
    # every resting MM order is tracked
    mm_live = {o.oid for o in sim.book.orders.values() if o.owner == 1}
    assert mm_live <= {v for v in sim.mm_orders.values() if v is not None}


def test_common_random_numbers():
    """Different strategies on the same seed see the identical fair-value path."""
    a = MarketSimulator(MarketConfig(seed=9), strategy=GLFTMarketMaker(MMParams(alpha_mode="none")))
    b = MarketSimulator(MarketConfig(seed=9), strategy=GLFTMarketMaker(MMParams(gamma=0.5)))
    a.run_for(30)
    b.run_for(30)
    assert abs(a.fv - b.fv) < 1e-9


def test_quotes_skew_against_inventory():
    from tessera.sim.market import Snapshot
    mm = GLFTMarketMaker(MMParams(alpha_mode="none", kappa=1.5, A=10, sigma=0.5, gamma=0.5))
    flat = mm.on_market(Snapshot(1, 500000, 500, 500100, 500, [], [], [], 0))
    mm2 = GLFTMarketMaker(MMParams(alpha_mode="none", kappa=1.5, A=10, sigma=0.5, gamma=0.5))
    long_ = mm2.on_market(Snapshot(1, 500000, 500, 500100, 500, [], [], [], 2000))
    assert flat[0] < flat[2]
    assert long_[0] <= flat[0] and long_[2] <= flat[2]   # long inventory -> shade both quotes down
