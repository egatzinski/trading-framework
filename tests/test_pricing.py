from __future__ import annotations

import pytest

from conftest import T0, make_book
from trading_framework.models import OrderBook, PriceLevel
from trading_framework.pricing import depth_imbalance, microprice, mid_price, spread, vwmp


def test_mid_and_spread():
    book = make_book(99.0, 101.0)
    assert mid_price(book) == 100.0
    assert spread(book) == 2.0


def test_mid_raises_on_empty_side():
    with pytest.raises(ValueError):
        mid_price(OrderBook("X", (), (PriceLevel(1, 1),), T0))


def test_vwmp_hand_computed(five_level_book):
    # level mids: 100, 100, 100 -> any weighting gives 100
    assert vwmp(five_level_book) == pytest.approx(100.0)


def test_vwmp_weights_by_level_volume():
    book = OrderBook(
        "X",
        bids=[PriceLevel(99, 1), PriceLevel(97, 3)],
        asks=[PriceLevel(101, 1), PriceLevel(105, 1)],
        timestamp=T0,
    )
    # level 1: mid 100, weight 2; level 2: mid 101, weight 4 -> (200 + 404) / 6
    assert vwmp(book) == pytest.approx(604 / 6)
    assert vwmp(book, levels=1) == pytest.approx(100.0)


def test_vwmp_uses_shallower_side_depth():
    book = OrderBook(
        "X", bids=[PriceLevel(99, 1)], asks=[PriceLevel(101, 1), PriceLevel(200, 100)], timestamp=T0
    )
    assert vwmp(book, levels=5) == pytest.approx(100.0)


def test_vwmp_errors():
    with pytest.raises(ValueError, match="positive"):
        vwmp(make_book(99, 101), levels=0)
    with pytest.raises(ValueError, match="zero"):
        vwmp(make_book(99, 101, bid_qty=0, ask_qty=0))


def test_microprice_leans_toward_ask_when_bid_heavy():
    book = make_book(99.0, 101.0, bid_qty=3.0, ask_qty=1.0)
    # (99*1 + 101*3) / 4
    assert microprice(book) == pytest.approx(100.5)


def test_depth_imbalance(five_level_book):
    # bids 4.5, asks 4.5
    assert depth_imbalance(five_level_book) == pytest.approx(0.0)
    assert depth_imbalance(make_book(99, 101, bid_qty=3, ask_qty=1)) == pytest.approx(0.5)
    assert depth_imbalance(five_level_book, levels=1) == pytest.approx((1.5 - 2.0) / 3.5)
