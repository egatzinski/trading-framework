from __future__ import annotations

import pytest

from conftest import books_from_mids, make_book
from trading_framework.models import OrderBook, PriceLevel
from trading_framework.strategies import (
    STRATEGIES,
    ImbalanceStrategy,
    RSIStrategy,
    Signal,
    build_strategy,
)

FALLING = [100, 99, 98, 97, 96]
RISING = [100, 101, 102, 103, 104]


def feed(strategy, mids, position):
    return [strategy.on_book(b, position) for b in books_from_mids(mids)]


def test_rsi_holds_during_warmup():
    s = RSIStrategy(period=4)
    assert feed(s, FALLING[:4], position=0) == [Signal.HOLD] * 4


def test_rsi_buys_when_oversold_and_flat():
    assert feed(RSIStrategy(period=4), FALLING, position=0)[-1] is Signal.BUY


def test_rsi_does_not_buy_when_already_long():
    assert feed(RSIStrategy(period=4), FALLING, position=1)[-1] is Signal.HOLD


def test_rsi_sells_when_overbought_and_long():
    assert feed(RSIStrategy(period=4), RISING, position=1)[-1] is Signal.SELL


def test_rsi_does_not_sell_when_flat():
    assert feed(RSIStrategy(period=4), RISING, position=0)[-1] is Signal.HOLD


def test_rsi_vwmp_price_source_differs_from_mid():
    # Top level rising, deep (heavier) level falling: mid-RSI sees a rally, VWMP-RSI a sell-off.
    def book(i):
        return OrderBook(
            "X",
            bids=[PriceLevel(100 + i - 0.5, 1), PriceLevel(100 - 3 * i - 0.5, 50)],
            asks=[PriceLevel(100 + i + 0.5, 1), PriceLevel(100 - 3 * i + 0.5, 50)],
            timestamp=make_book(1, 2).timestamp,
        )

    mid_s, vw_s = RSIStrategy(period=3), RSIStrategy(period=3, price="vwmp")
    for i in range(4):
        mid_s.on_book(book(i), 0)
        vw_s.on_book(book(i), 0)
    assert mid_s.state()["rsi"] == 100.0
    assert vw_s.state()["rsi"] == 0.0


@pytest.mark.parametrize("kwargs", [{"buy_below": 70, "sell_above": 30}, {"price": "last"}])
def test_rsi_rejects_bad_params(kwargs):
    with pytest.raises(ValueError):
        RSIStrategy(**kwargs)


def test_imbalance_enters_on_bid_heavy_book_and_exits_when_it_flips():
    s = ImbalanceStrategy(levels=1, span=2, entry=0.3, exit=0.0)
    bid_heavy = make_book(99, 101, bid_qty=9, ask_qty=1)  # imbalance 0.8
    ask_heavy = make_book(99, 101, bid_qty=1, ask_qty=9)  # imbalance -0.8
    assert s.on_book(bid_heavy, 0) is Signal.HOLD  # warming up
    assert s.on_book(bid_heavy, 0) is Signal.BUY
    assert s.on_book(ask_heavy, 1) is Signal.SELL  # EMA: 0.8 + 2/3 * (-1.6) < 0


def test_imbalance_rejects_bad_bands():
    with pytest.raises(ValueError):
        ImbalanceStrategy(entry=0.1, exit=0.2)


def test_registry():
    assert set(STRATEGIES) == {"rsi", "imbalance"}
    assert isinstance(build_strategy("rsi", period=5), RSIStrategy)
    with pytest.raises(ValueError, match="unknown strategy"):
        build_strategy("nope")
