"""Market-data source interface shared by live and replay feeds."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from trading_framework.models import OrderBook


@runtime_checkable
class MarketDataSource(Protocol):
    """Anything that can be connected to and streams :class:`OrderBook` snapshots.

    The trading engine only depends on this protocol, so live and historical data run
    through exactly the same code path.
    """

    async def connect(self) -> None:
        """Open the underlying connection or file."""

    async def disconnect(self) -> None:
        """Release resources. Must be safe to call more than once."""

    def stream(self) -> AsyncIterator[OrderBook]:
        """Yield order-book snapshots until the source is exhausted or closed."""
        ...
