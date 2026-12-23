"""Live Binance partial-depth feed over a public websocket (no API key needed)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from trading_framework.models import OrderBook, PriceLevel

log = logging.getLogger(__name__)

MAX_BACKOFF_S = 30.0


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

    Binance closes every connection after 24 hours, and networks drop. When the connection is
    lost, :meth:`stream` reconnects with exponential backoff and carries on. It raises
    ``ConnectionError`` after ``max_retries`` consecutive attempts without a message.

    Example:
        >>> feed = BinanceFeed("BTCUSDT", depth=5)  # doctest: +SKIP
        >>> await feed.connect()                     # doctest: +SKIP
        >>> async for book in feed.stream(): ...     # doctest: +SKIP
    """

    def __init__(
        self,
        symbol: str = "BTCUSDT",
        depth: int = 5,
        interval_ms: int = 1000,
        max_retries: int = 8,
        backoff_s: float = 1.0,
    ) -> None:
        self.config = BinanceFeedConfig(symbol=symbol.upper(), depth=depth, interval_ms=interval_ms)
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        self.skipped = 0
        self.reconnects = 0
        self._ws: Any = None

    async def connect(self) -> None:
        """Open the websocket connection. Raises ``OSError`` if that is not possible."""
        # Imported lazily so replay/backtests do not need the websocket stack.
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException

        try:
            self._ws = await connect(
                self.config.url, ping_interval=20, ping_timeout=20, close_timeout=5, max_queue=256
            )
        except WebSocketException as exc:  # e.g. HTTP 451 where Binance is not available
            raise ConnectionError(f"Binance refused the connection: {exc}") from exc

    async def disconnect(self) -> None:
        """Close the websocket if open."""
        if self._ws is not None:
            try:
                await self._ws.close()
            finally:
                self._ws = None

    async def stream(self) -> AsyncIterator[OrderBook]:
        """Yield snapshots as they arrive; malformed or empty messages are skipped."""
        from websockets.exceptions import ConnectionClosed

        if self._ws is None:
            raise RuntimeError("not connected; call connect() first")
        failures = 0
        while True:
            try:
                async for message in self._ws:
                    failures = 0
                    book = self._parse(message)
                    if book is not None:
                        yield book
            except ConnectionClosed as exc:
                log.warning("connection lost: %s", exc)
            if self._ws is None:  # disconnect() was called: stop instead of reconnecting
                return
            # The loop also ends without an exception when the server closes normally.
            failures = await self._reconnect(failures)

    def _parse(self, message: str | bytes) -> OrderBook | None:
        try:
            book = parse_depth_message(json.loads(message), self.config.symbol)
        except (ValueError, KeyError, TypeError) as exc:
            self.skipped += 1
            log.warning("skipping malformed message: %s", exc)
            return None
        if not book.is_valid():
            self.skipped += 1
            return None
        return book

    async def _reconnect(self, failures: int) -> int:
        """Open a new connection and return the updated count of consecutive failures."""
        await self.disconnect()
        while failures < self.max_retries:
            await asyncio.sleep(min(self.backoff_s * 2**failures, MAX_BACKOFF_S))
            failures += 1
            try:
                await self.connect()
            except OSError as exc:
                log.warning("reconnect attempt %d failed: %s", failures, exc)
                continue
            self.reconnects += 1
            return failures
        raise ConnectionError(f"lost the Binance feed after {self.max_retries} reconnect attempts")
