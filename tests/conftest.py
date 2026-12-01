from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from trading_framework.models import OrderBook, PriceLevel

T0 = datetime(2024, 1, 1, tzinfo=UTC)
EXAMPLE_FILE = Path(__file__).resolve().parents[1] / "examples" / "btcusdt_sample.jsonl"


def make_book(
    bid: float,
    ask: float,
    bid_qty: float = 1.0,
    ask_qty: float = 1.0,
    i: int = 0,
    symbol: str = "BTCUSDT",
) -> OrderBook:
    """One-level book."""
    return OrderBook(
        symbol=symbol,
        bids=(PriceLevel(bid, bid_qty),),
        asks=(PriceLevel(ask, ask_qty),),
        timestamp=T0 + timedelta(seconds=i),
    )


def books_from_mids(mids: Sequence[float], half_spread: float = 0.5) -> list[OrderBook]:
    return [make_book(m - half_spread, m + half_spread, i=i) for i, m in enumerate(mids)]


class ListSource:
    """In-memory MarketDataSource for deterministic engine tests."""

    def __init__(self, books: Iterable[OrderBook]) -> None:
        self.books = list(books)
        self.connected = False
        self.disconnect_calls = 0

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False
        self.disconnect_calls += 1

    async def stream(self) -> AsyncIterator[OrderBook]:
        for b in self.books:
            yield b


@pytest.fixture
def five_level_book() -> OrderBook:
    return OrderBook(
        symbol="BTCUSDT",
        bids=[PriceLevel(99.5, 1.5), PriceLevel(98.5, 2.0), PriceLevel(97.5, 1.0)],
        asks=[PriceLevel(100.5, 2.0), PriceLevel(101.5, 1.5), PriceLevel(102.5, 1.0)],
        timestamp=T0,
    )
