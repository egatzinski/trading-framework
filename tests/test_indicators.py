from __future__ import annotations

import pytest

from trading_framework.indicators import EMA, RSI


def test_rsi_not_ready_until_period_plus_one_prices():
    # Regression: an earlier version redefined `is_ready` as a plain method, which made the
    # property always truthy and let the strategy trade from the very first tick.
    rsi = RSI(period=3)
    for p in (10, 11, 13):
        assert rsi.update(p) is None
        assert rsi.is_ready is False
    assert rsi.update(12) is not None
    assert rsi.is_ready is True


def test_rsi_hand_computed_value():
    rsi = RSI(period=3)
    for p in (10, 11, 13, 12):
        rsi.update(p)
    # gains 1 + 2 = 3, losses 1 -> RS = 3 -> RSI = 75
    assert rsi.value == pytest.approx(75.0)


def test_rsi_rolls_the_window():
    rsi = RSI(period=2)
    for p in (100, 50, 51, 52):  # the big drop leaves the window after two more prices
        rsi.update(p)
    assert rsi.value == pytest.approx(100.0)


@pytest.mark.parametrize(
    ("prices", "expected"),
    [((1, 2, 3, 4), 100.0), ((4, 3, 2, 1), 0.0), ((5, 5, 5, 5), 50.0), ((1, 2, 1, 2), 200 / 3)],
)
def test_rsi_edge_cases(prices, expected):
    rsi = RSI(period=3)
    for p in prices:
        rsi.update(p)
    assert rsi.value == pytest.approx(expected)


def test_rsi_invalid_period():
    with pytest.raises(ValueError):
        RSI(0)


def test_ema():
    ema = EMA(span=3)  # alpha = 0.5
    assert ema.update(10) == 10
    assert ema.update(20) == 15
    assert not ema.is_ready
    assert ema.update(5) == 10
    assert ema.is_ready
    with pytest.raises(ValueError):
        EMA(0)
