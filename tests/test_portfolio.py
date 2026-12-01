from __future__ import annotations

import pytest

from trading_framework.models import Order, Side
from trading_framework.portfolio import Portfolio, realised_pnl


def test_round_trip_pnl():
    p = Portfolio()
    p.buy(100.0, 2.0)
    assert not p.is_flat
    trade = p.sell(110.0, 2.0)
    assert trade.pnl == pytest.approx(20.0)
    assert p.realised_pnl == pytest.approx(20.0)
    assert p.is_flat


def test_losing_trade_and_accumulation():
    p = Portfolio()
    p.buy(100.0, 1.0)
    p.sell(110.0, 1.0)
    p.buy(105.0, 1.0)
    p.sell(95.0, 1.0)
    assert p.realised_pnl == pytest.approx(0.0)
    assert [t.pnl for t in p.trades] == pytest.approx([10.0, -10.0])


def test_fees_charged_on_both_legs():
    p = Portfolio(fee_bps=10)  # 0.1%
    p.buy(100.0, 1.0)
    trade = p.sell(100.0, 1.0)
    assert trade.fees == pytest.approx(0.2)
    assert trade.pnl == pytest.approx(-0.2)


def test_equity_marks_open_position():
    p = Portfolio(fee_bps=10)
    assert p.equity(123.0) == 0.0
    p.buy(100.0, 2.0)
    assert p.equity(105.0) == pytest.approx(10.0 - 0.2)


@pytest.mark.parametrize(
    "ops",
    [
        [("sell", 100, 1)],
        [("buy", 100, 1), ("buy", 100, 1)],
        [("buy", 100, 1), ("sell", 100, 2)],
        [("buy", 100, 0)],
    ],
)
def test_invalid_sequences_raise(ops):
    p = Portfolio()
    with pytest.raises(ValueError):
        for side, price, qty in ops:
            getattr(p, side)(price, qty)


def test_realised_pnl_from_orders():
    orders = [
        Order(Side.BUY, 0.001, 77267.42),
        Order(Side.SELL, 0.001, 77278.27),
    ]
    assert realised_pnl(orders) == pytest.approx((77278.27 - 77267.42) * 0.001)
