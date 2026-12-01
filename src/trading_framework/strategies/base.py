"""Strategy interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum

from trading_framework.models import OrderBook


class Signal(StrEnum):
    """Instruction emitted by a strategy on each snapshot."""

    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class Strategy(ABC):
    """A stateful, long-only, single-position strategy.

    The engine calls :meth:`on_book` once per snapshot with the current position (0 when flat).
    Strategies own their indicators but never their position: position and PnL live in
    :class:`trading_framework.portfolio.Portfolio`, so any strategy can be plugged into the
    same engine, live or in a backtest.
    """

    name: str = "strategy"

    @abstractmethod
    def on_book(self, book: OrderBook, position: float) -> Signal:
        """Consume a snapshot and return BUY (only when flat), SELL (only when long) or HOLD."""

    def state(self) -> dict[str, float | None]:
        """Indicator values for display/logging. Override to expose internals."""
        return {}

    def describe(self) -> str:
        """One-line description of the configured parameters."""
        return self.name
