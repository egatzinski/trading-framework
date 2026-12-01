"""Streaming technical indicators (O(1) memory, one update per tick)."""

from __future__ import annotations

from collections import deque


class RSI:
    """Relative Strength Index over the last ``period`` price changes.

    Uses simple averages of gains and losses (Cutler's RSI) rather than Wilder's
    exponential smoothing, so the value depends only on the last ``period + 1`` prices:

        RS  = mean(gains) / mean(losses)
        RSI = 100 - 100 / (1 + RS)

    Edge cases: no movement -> 50, no losses -> 100, no gains -> 0.
    """

    def __init__(self, period: int = 14) -> None:
        if period <= 0:
            raise ValueError("RSI period must be positive")
        self.period = period
        self._prices: deque[float] = deque(maxlen=period + 1)
        self._value: float | None = None

    @property
    def is_ready(self) -> bool:
        """True once ``period + 1`` prices (``period`` changes) have been observed."""
        return len(self._prices) == self.period + 1

    @property
    def value(self) -> float | None:
        """Latest RSI in ``[0, 100]``, or ``None`` during warm-up."""
        return self._value

    def update(self, price: float) -> float | None:
        """Add a price observation and return the updated RSI (``None`` while warming up)."""
        self._prices.append(price)
        if self.is_ready:
            self._value = self._calculate()
        return self._value

    def _calculate(self) -> float:
        prices = self._prices
        gains = 0.0
        losses = 0.0
        for prev, curr in zip(prices, list(prices)[1:], strict=False):
            delta = curr - prev
            if delta > 0:
                gains += delta
            else:
                losses -= delta
        if gains == 0.0 and losses == 0.0:
            return 50.0
        if losses == 0.0:
            return 100.0
        if gains == 0.0:
            return 0.0
        rs = gains / losses  # the 1/period normalisation cancels
        return 100.0 - 100.0 / (1.0 + rs)


class EMA:
    """Exponential moving average with ``alpha = 2 / (span + 1)``.

    Seeded with the first observation; reports ready after ``span`` observations.
    """

    def __init__(self, span: int) -> None:
        if span <= 0:
            raise ValueError("EMA span must be positive")
        self.span = span
        self.alpha = 2.0 / (span + 1.0)
        self._value: float | None = None
        self._count = 0

    @property
    def is_ready(self) -> bool:
        """True once ``span`` observations have been seen."""
        return self._count >= self.span

    @property
    def value(self) -> float | None:
        """Current EMA, or ``None`` before the first observation."""
        return self._value

    def update(self, x: float) -> float:
        """Add an observation and return the updated EMA."""
        self._count += 1
        self._value = x if self._value is None else self._value + self.alpha * (x - self._value)
        return self._value
