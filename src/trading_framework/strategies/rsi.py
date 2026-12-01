"""RSI mean-reversion strategy."""

from __future__ import annotations

from typing import Literal

from trading_framework.indicators import RSI
from trading_framework.models import OrderBook
from trading_framework.pricing import mid_price, vwmp
from trading_framework.strategies.base import Signal, Strategy

PriceSource = Literal["mid", "vwmp"]


class RSIStrategy(Strategy):
    """Buy when RSI drops below ``buy_below`` while flat; sell when it rises above ``sell_above``.

    Args:
        period: RSI look-back in ticks.
        buy_below: oversold threshold.
        sell_above: overbought threshold.
        price: reference price fed to the RSI, ``"mid"`` or ``"vwmp"``.
        vwmp_levels: depth used when ``price="vwmp"``.
    """

    name = "rsi"

    def __init__(
        self,
        period: int = 14,
        buy_below: float = 30.0,
        sell_above: float = 70.0,
        price: PriceSource = "mid",
        vwmp_levels: int = 5,
    ) -> None:
        if not 0.0 <= buy_below < sell_above <= 100.0:
            raise ValueError("need 0 <= buy_below < sell_above <= 100")
        if price not in ("mid", "vwmp"):
            raise ValueError("price must be 'mid' or 'vwmp'")
        self.rsi = RSI(period)
        self.buy_below = buy_below
        self.sell_above = sell_above
        self.price = price
        self.vwmp_levels = vwmp_levels

    def _reference_price(self, book: OrderBook) -> float:
        return mid_price(book) if self.price == "mid" else vwmp(book, self.vwmp_levels)

    def on_book(self, book: OrderBook, position: float) -> Signal:
        """Update RSI and compare with thresholds."""
        value = self.rsi.update(self._reference_price(book))
        if value is None:
            return Signal.HOLD
        if position == 0 and value < self.buy_below:
            return Signal.BUY
        if position > 0 and value > self.sell_above:
            return Signal.SELL
        return Signal.HOLD

    def state(self) -> dict[str, float | None]:
        """Current RSI."""
        return {"rsi": self.rsi.value}

    def describe(self) -> str:
        """Parameter summary."""
        return (
            f"rsi(period={self.rsi.period}, buy<{self.buy_below:g}, "
            f"sell>{self.sell_above:g}, price={self.price})"
        )
