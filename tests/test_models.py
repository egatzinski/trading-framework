from __future__ import annotations

import pytest

from conftest import T0, make_book
from trading_framework.models import Order, OrderBook, PriceLevel, Side, split_symbol


def test_orderbook_stores_tuples_and_round_trips(five_level_book):
    assert isinstance(five_level_book.bids, tuple)
    again = OrderBook.from_dict(five_level_book.to_dict())
    assert again == five_level_book


def test_from_dict_accepts_pair_levels_and_naive_timestamp():
    book = OrderBook.from_dict(
        {
            "symbol": "ETHUSDT",
            "timestamp": "2024-01-01T00:00:00",
            "bids": [["10.0", "2"]],
            "asks": [["11.0", "3"]],
        }
    )
    assert book.bids[0] == PriceLevel(10.0, 2.0)
    assert book.timestamp == T0


def test_from_dict_rejects_missing_fields():
    with pytest.raises(KeyError, match="bids"):
        OrderBook.from_dict({"symbol": "X", "timestamp": "2024-01-01", "asks": []})


@pytest.mark.parametrize(
    ("bid", "ask", "valid"), [(99.0, 100.0, True), (100.0, 100.0, False), (101.0, 100.0, False)]
)
def test_is_valid_rejects_crossed_or_locked(bid, ask, valid):
    assert make_book(bid, ask).is_valid() is valid


def test_empty_side_is_invalid_and_best_raises():
    book = OrderBook("X", bids=(), asks=(PriceLevel(1, 1),), timestamp=T0)
    assert not book.is_valid()
    with pytest.raises(ValueError, match="no bids"):
        _ = book.best_bid


def test_order_line_round_trip_is_exact():
    order = Order(Side.BUY, quantity=0.001, price=77160.125, base="BTC", quote="USDT")
    line = order.to_line()
    assert line == "buy qty=0.00100000 BTC for price=77160.125 USDT"
    assert Order.from_line(line) == order


def test_order_from_line_parses_legacy_two_decimal_format():
    order = Order.from_line("sell qty=0.00100000 BTC for price=77278.27 USDT")
    assert order.side is Side.SELL and order.price == 77278.27


def test_order_from_line_rejects_garbage():
    with pytest.raises(ValueError):
        Order.from_line("buy some bitcoin please")


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [("BTCUSDT", ("BTC", "USDT")), ("ETHBTC", ("ETH", "BTC")), ("FOO", ("FOO", "USD"))],
)
def test_split_symbol(symbol, expected):
    assert split_symbol(symbol) == expected
