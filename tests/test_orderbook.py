from tessera.book import BUY, SELL, OrderBook


def mk():
    b = OrderBook("T")
    b.add(1, BUY, 9900, 100)
    b.add(2, BUY, 9900, 200)
    b.add(3, BUY, 9800, 300)
    b.add(4, SELL, 10000, 100)
    b.add(5, SELL, 10100, 500)
    return b


def test_bbo_and_depth():
    b = mk()
    assert b.bbo() == (9900, 300, 10000, 100)
    bids, asks = b.depth(5)
    assert bids == [(9900, 300, 2), (9800, 300, 1)]
    assert asks == [(10000, 100, 1), (10100, 500, 1)]
    assert b.mid() == 9950


def test_price_time_priority():
    b = mk()
    fills = b.submit_market(SELL, 150)
    assert [(f.maker_oid, f.qty) for f in fills] == [(1, 100), (2, 50)]
    assert b.orders[2].qty == 150
    assert b.bbo()[1] == 150


def test_sweep_multiple_levels_and_rest():
    b = mk()
    fills, rest = b.submit_limit(10, BUY, 10100, 700)
    assert [(f.maker_oid, f.price, f.qty) for f in fills] == [(4, 10000, 100), (5, 10100, 500)]
    assert rest is not None and rest.qty == 100 and rest.price == 10100
    assert b.best_bid() == 10100 and b.best_ask() is None
    assert not b.is_crossed()


def test_partial_cancel_keeps_priority_replace_loses_it():
    b = mk()
    b.cancel(1, 50)                      # partial: still first in queue
    assert b.queue_ahead(2) == 50
    b.replace(1, 11, 9900, 50)           # replace: goes to the back
    assert b.queue_ahead(11) == 200
    assert b.queue_ahead(2) == 0


def test_execute_and_delete_remove_empty_levels():
    b = mk()
    b.execute(4, 100)
    assert b.best_ask() == 10100
    b.delete(3)
    assert 9800 not in b.bid_levels and 9800 not in b.bid_prices
    assert len(b) == 3
