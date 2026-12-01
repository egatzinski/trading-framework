from __future__ import annotations

import asyncio

import pytest

from conftest import ListSource, books_from_mids, make_book
from trading_framework.engine import EngineConfig, fill_price, run
from trading_framework.feeds import FileReplay
from trading_framework.io import BookRecorder, OrderLog, read_orders
from trading_framework.models import Side
from trading_framework.portfolio import realised_pnl
from trading_framework.strategies import RSIStrategy
from trading_framework.strategies.base import Signal, Strategy

# down 5, up 5: RSI(4) buys at the bottom, sells at the top
V_SHAPE = [100, 99, 98, 97, 96, 97, 98, 99, 100, 101]


class Scripted(Strategy):
    """Emits a fixed sequence of signals."""

    name = "scripted"

    def __init__(self, signals):
        self.signals = iter(signals)

    def on_book(self, book, position):
        return next(self.signals, Signal.HOLD)


def run_sync(books, strategy, **kw):
    cfg_kw = {k: kw.pop(k) for k in list(kw) if k in ("quantity", "fill", "fee_bps", "max_updates")}
    return asyncio.run(run(ListSource(books), strategy, EngineConfig(**cfg_kw), **kw))


def test_rsi_v_shape_round_trip_touch_fills():
    result = run_sync(books_from_mids(V_SHAPE), RSIStrategy(period=4), quantity=1.0, fill="touch")
    assert [o.side for o in result.orders] == [Side.BUY, Side.SELL]
    buy, sell = result.orders
    assert buy.price == 96.5  # ask at mid 96
    assert sell.price == 98.5  # bid at mid 99: RSI(4) first exceeds 70 there
    assert result.realised_pnl == pytest.approx(2.0)
    assert result.open_position == 0


def test_mid_fill_is_more_optimistic_than_touch():
    books = books_from_mids(V_SHAPE)
    touch = run_sync(books, RSIStrategy(period=4), quantity=1.0, fill="touch")
    mid = run_sync(books, RSIStrategy(period=4), quantity=1.0, fill="mid")
    assert mid.realised_pnl - touch.realised_pnl == pytest.approx(1.0)  # one full spread


def test_fill_price():
    book = make_book(99, 101)
    assert fill_price(book, Side.BUY, "touch") == 101
    assert fill_price(book, Side.SELL, "touch") == 99
    assert fill_price(book, Side.BUY, "mid") == 100


def test_invalid_books_are_counted_not_traded():
    books = [make_book(100, 99, i=0), make_book(99, 101, i=1)]
    result = run_sync(books, Scripted([Signal.BUY]))
    assert result.n_updates == 2 and result.n_invalid == 1
    assert len(result.orders) == 1
    assert result.orders[0].timestamp == books[1].timestamp


def test_max_updates_and_disconnect():
    source = ListSource(books_from_mids(range(100, 120)))
    result = asyncio.run(run(source, RSIStrategy(), EngineConfig(max_updates=5)))
    assert result.n_updates == 5
    assert len(result.equity_curve) == 5
    assert source.disconnect_calls == 1


def test_equity_curve_marks_open_position():
    books = books_from_mids([100, 105, 95])
    result = run_sync(books, Scripted([Signal.BUY]), quantity=1.0, fill="mid")
    assert [e for _, e in result.equity_curve] == [0.0, 5.0, -5.0]


def test_order_log_reproduces_realised_pnl(tmp_path):
    log_path = tmp_path / "orders.txt"
    books = books_from_mids(V_SHAPE * 3)
    result = run_sync(books, RSIStrategy(period=4), quantity=0.5, order_log=OrderLog(log_path))
    assert len(result.orders) >= 4
    assert realised_pnl(read_orders(log_path)) == pytest.approx(result.realised_pnl, abs=1e-12)


def test_recorded_feed_replays_identically(tmp_path):
    path = tmp_path / "feed.jsonl"
    books = books_from_mids(V_SHAPE)
    live = run_sync(books, RSIStrategy(period=4), recorder=BookRecorder(path))
    replay = asyncio.run(run(FileReplay(path), RSIStrategy(period=4)))
    assert replay.orders == live.orders
    assert replay.equity_curve == live.equity_curve
