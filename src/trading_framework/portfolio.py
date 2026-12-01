"""Position and realised-PnL tracking for a long-only, single-position book."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from trading_framework.models import Order, Side

_QTY_TOL = 1e-12


@dataclass(frozen=True, slots=True)
class Trade:
    """A completed round trip (buy then sell)."""

    quantity: float
    entry_price: float
    exit_price: float
    fees: float = 0.0
    entry_time: datetime | None = None
    exit_time: datetime | None = None

    @property
    def gross_pnl(self) -> float:
        """PnL before fees, in quote currency."""
        return (self.exit_price - self.entry_price) * self.quantity

    @property
    def pnl(self) -> float:
        """PnL after fees, in quote currency."""
        return self.gross_pnl - self.fees


class Portfolio:
    """Tracks one long position at a time and accumulates realised PnL.

    Args:
        fee_bps: proportional fee charged on the notional of every fill, in basis points.
    """

    def __init__(self, fee_bps: float = 0.0) -> None:
        if fee_bps < 0:
            raise ValueError("fee_bps must be non-negative")
        self.fee_rate = fee_bps / 10_000.0
        self.position = 0.0
        self.entry_price: float | None = None
        self.realised_pnl = 0.0
        self.trades: list[Trade] = []
        self._entry_fee = 0.0
        self._entry_time: datetime | None = None

    @property
    def is_flat(self) -> bool:
        """True when no position is held."""
        return self.position == 0.0

    def buy(self, price: float, quantity: float, timestamp: datetime | None = None) -> None:
        """Open a long position.

        Raises:
            ValueError: if a position is already open or the quantity is not positive.
        """
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        if not self.is_flat:
            raise ValueError("buy while a position is already open")
        self.position = quantity
        self.entry_price = price
        self._entry_fee = price * quantity * self.fee_rate
        self._entry_time = timestamp

    def sell(self, price: float, quantity: float, timestamp: datetime | None = None) -> Trade:
        """Close the open position and realise its PnL.

        Raises:
            ValueError: if flat or if ``quantity`` differs from the open position.
        """
        if self.is_flat or self.entry_price is None:
            raise ValueError("sell without an open position")
        if abs(quantity - self.position) > _QTY_TOL:
            raise ValueError("sell quantity does not match open position")
        fees = self._entry_fee + price * quantity * self.fee_rate
        trade = Trade(
            quantity=quantity,
            entry_price=self.entry_price,
            exit_price=price,
            fees=fees,
            entry_time=self._entry_time,
            exit_time=timestamp,
        )
        self.trades.append(trade)
        self.realised_pnl += trade.pnl
        self.position = 0.0
        self.entry_price = None
        self._entry_fee = 0.0
        self._entry_time = None
        return trade

    def apply(self, order: Order) -> Trade | None:
        """Apply an order; returns the closed :class:`Trade` for sells."""
        if order.side is Side.BUY:
            self.buy(order.price, order.quantity, order.timestamp)
            return None
        return self.sell(order.price, order.quantity, order.timestamp)

    def equity(self, mark: float) -> float:
        """Realised PnL plus the open position marked at ``mark``, net of the entry fee paid."""
        if self.is_flat or self.entry_price is None:
            return self.realised_pnl
        return self.realised_pnl + (mark - self.entry_price) * self.position - self._entry_fee


def realised_pnl(orders: Iterable[Order], fee_bps: float = 0.0) -> float:
    """Replay a sequence of orders through a fresh :class:`Portfolio` and return realised PnL."""
    book = Portfolio(fee_bps=fee_bps)
    for order in orders:
        book.apply(order)
    return book.realised_pnl
