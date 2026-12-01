"""Live Binance partial-depth feed over a public websocket (no API key needed)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from trading_framework.models import OrderBook, PriceLevel

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BinanceFeedConfig:
    """Stream parameters. Binance partial-depth streams support depth 5/10/20 at 100 or 1000 ms."""

    symbol: str = "BTCUSDT"
    depth: int = 5
    interval_ms: int = 1000
    base_url: str = "wss://stream.binance.com:9443/ws"

    def __post_init__(self) -> None:
        if self.depth not in (5, 10, 20):
            raise ValueError("depth must be 5, 10 or 20")
        if self.interval_ms not in (100, 1000):
            raise ValueError("interval_ms must be 100 or 1000")

    @property
    def stream_name(self) -> str:
        """E.g. ``btcusdt@depth5@1000ms``."""
        return f"{self.symbol.lower()}@depth{self.depth}@{self.interval_ms}ms"

    @property
    def url(self) -> str:
        """Full websocket URL."""
        return f"{self.base_url}/{self.stream_name}"


def parse_depth_message(data: Mapping[str, Any], symbol: str) -> OrderBook:
    """Convert a Binance partial-depth payload into an :class:`OrderBook`.

    Accepts both the raw stream payload (``{"lastUpdateId", "bids", "asks"}``) and the
    diff-style keys ``b``/``a`` with event time ``E`` in milliseconds. If no event time is
    present the local receive time is used.
    """
    bids_raw = data.get("bids", data.get("b"))
    asks_raw = data.get("asks", data.get("a"))
    if bids_raw is None or asks_raw is None:
        raise KeyError("message has no bids/asks")
    bids = tuple(PriceLevel(float(p), float(q)) for p, q in bids_raw)
    asks = tuple(PriceLevel(float(p), float(q)) for p, q in asks_raw)
    if "E" in data:
        ts = datetime.fromtimestamp(float(data["E"]) / 1000.0, tz=UTC)
    else:
        ts = datetime.now(UTC)
    return OrderBook(symbol=symbol, bids=bids, asks=asks, timestamp=ts)


class BinanceFeed:
    """Stream live top-N order-book snapshots from Binance.

    Example:
        >>> feed = BinanceFeed("BTCUSDT", depth=5)  # doctest: +SKIP
        >>> await feed.connect()                     # doctest: +SKIP
        >>> async for book in feed.stream(): ...     # doctest: +SKIP
    """

    def __init__(self, symbol: str = "BTCUSDT", depth: int = 5, interval_ms: int = 1000) -> None:
        self.config = BinanceFeedConfig(symbol=symbol.upper(), depth=depth, interval_ms=interval_ms)
        self.skipped = 0
        self._ws: Any = None

    async def connect(self) -> None:
        """Open the websocket connection."""
        # Imported lazily so replay/backtests do not need the websocket stack.
        from websockets.asyncio.client import connect

        self._ws = await connect(
            self.config.url, ping_interval=20, ping_timeout=20, close_timeout=5, max_queue=256
        )

    async def disconnect(self) -> None:
        """Close the websocket if open."""
        if self._ws is not None:
            try:
                await self._ws.close()
            finally:
                self._ws = None

    async def stream(self) -> AsyncIterator[OrderBook]:
        """Yield snapshots as they arrive; malformed or empty messages are skipped."""
        if self._ws is None:
            raise RuntimeError("not connected; call connect() first")
        async for message in self._ws:
            try:
                book = parse_depth_message(json.loads(message), self.config.symbol)
            except (ValueError, KeyError, TypeError) as exc:
                self.skipped += 1
                log.warning("skipping malformed message: %s", exc)
                continue
            if not book.is_valid():
                self.skipped += 1
                continue
            yield book
