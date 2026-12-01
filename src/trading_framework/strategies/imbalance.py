"""Order-book imbalance strategy."""

from __future__ import annotations

from trading_framework.indicators import EMA
from trading_framework.models import OrderBook
from trading_framework.pricing import depth_imbalance
from trading_framework.strategies.base import Signal, Strategy


class ImbalanceStrategy(Strategy):
    """Go long when smoothed resting-depth imbalance favours the bid; exit when it fades.

    The signal is an EMA of :func:`~trading_framework.pricing.depth_imbalance` over the top
    ``levels`` levels. Enter when it exceeds ``entry`` while flat, exit when it falls below
    ``exit`` while long (``exit < entry`` gives hysteresis and limits churn).

    This is a microstructure-flavoured counterpart to the RSI strategy: it reacts to the
    shape of the book rather than to past price changes.
    """

    name = "imbalance"

    def __init__(
        self, levels: int = 5, span: int = 10, entry: float = 0.3, exit: float = 0.0
    ) -> None:
        if not -1.0 <= exit < entry <= 1.0:
            raise ValueError("need -1 <= exit < entry <= 1")
        self.levels = levels
        self.ema = EMA(span)
        self.entry = entry
        self.exit = exit

    def on_book(self, book: OrderBook, position: float) -> Signal:
        """Update the smoothed imbalance and compare with the bands."""
        value = self.ema.update(depth_imbalance(book, self.levels))
        if not self.ema.is_ready:
            return Signal.HOLD
        if position == 0 and value > self.entry:
            return Signal.BUY
        if position > 0 and value < self.exit:
            return Signal.SELL
        return Signal.HOLD

    def state(self) -> dict[str, float | None]:
        """Current smoothed imbalance."""
        return {"imbalance": self.ema.value}

    def describe(self) -> str:
        """Parameter summary."""
        return (
            f"imbalance(levels={self.levels}, span={self.ema.span}, "
            f"entry>{self.entry:g}, exit<{self.exit:g})"
        )
