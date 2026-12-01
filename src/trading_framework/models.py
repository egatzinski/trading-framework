"""Core data models: order-book snapshots and orders."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


@dataclass(frozen=True, slots=True)
class PriceLevel:
    """A single price level of an order book."""

    price: float
    quantity: float


@dataclass(frozen=True, slots=True)
class OrderBook:
    """Immutable order-book snapshot.

    Bids are sorted best (highest) first, asks best (lowest) first.
    """

    symbol: str
    bids: tuple[PriceLevel, ...]
    asks: tuple[PriceLevel, ...]
    timestamp: datetime

    def __post_init__(self) -> None:
        # Accept any iterable of levels but store tuples so the snapshot is truly immutable.
        object.__setattr__(self, "bids", tuple(self.bids))
        object.__setattr__(self, "asks", tuple(self.asks))

    @property
    def best_bid(self) -> PriceLevel:
        """Top-of-book bid. Raises ``ValueError`` if the bid side is empty."""
        if not self.bids:
            raise ValueError("order book has no bids")
        return self.bids[0]

    @property
    def best_ask(self) -> PriceLevel:
        """Top-of-book ask. Raises ``ValueError`` if the ask side is empty."""
        if not self.asks:
            raise ValueError("order book has no asks")
        return self.asks[0]

    def is_valid(self) -> bool:
        """True if both sides are populated and the book is not crossed."""
        return bool(self.bids and self.asks) and self.bids[0].price < self.asks[0].price

    def to_dict(self) -> dict[str, Any]:
        """Serialise to the normalised JSON-lines record format."""
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "bids": [{"price": lvl.price, "quantity": lvl.quantity} for lvl in self.bids],
            "asks": [{"price": lvl.price, "quantity": lvl.quantity} for lvl in self.asks],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> OrderBook:
        """Parse a normalised record (as written by :meth:`to_dict`).

        Raises:
            KeyError, TypeError, ValueError: if the record is malformed.
        """
        missing = [k for k in ("symbol", "timestamp", "bids", "asks") if k not in data]
        if missing:
            raise KeyError(f"missing fields: {', '.join(missing)}")
        ts = datetime.fromisoformat(str(data["timestamp"]))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return cls(
            symbol=str(data["symbol"]),
            bids=_parse_levels(data["bids"]),
            asks=_parse_levels(data["asks"]),
            timestamp=ts,
        )


def _parse_levels(raw: Iterable[Any]) -> tuple[PriceLevel, ...]:
    if not isinstance(raw, list):
        raise TypeError("levels must be a list")
    levels = []
    for lvl in raw:
        if isinstance(lvl, Mapping):
            levels.append(PriceLevel(float(lvl["price"]), float(lvl["quantity"])))
        else:  # [price, qty] pair, as in the Binance wire format
            price, qty = lvl
            levels.append(PriceLevel(float(price), float(qty)))
    return tuple(levels)


class Side(StrEnum):
    """Order side."""

    BUY = "buy"
    SELL = "sell"


_ORDER_RE = re.compile(
    r"^(?P<side>buy|sell)\s+qty=(?P<qty>[0-9.eE+-]+)\s+(?P<base>[A-Z0-9]+)\s+"
    r"for\s+price=(?P<price>[0-9.eE+-]+)\s+(?P<quote>[A-Z0-9]+)$"
)


@dataclass(frozen=True, slots=True)
class Order:
    """A simulated order. Orders are never sent to an exchange."""

    side: Side
    quantity: float
    price: float
    base: str = "BTC"
    quote: str = "USDT"
    timestamp: datetime | None = field(default=None, compare=False)

    def to_line(self) -> str:
        """Human-readable one-line form, e.g. ``buy qty=0.00100000 BTC for price=77160.125 USDT``.

        The price uses ``repr`` so the line round-trips exactly through :meth:`from_line`.
        """
        return (
            f"{self.side.value} qty={self.quantity:.8f} {self.base} "
            f"for price={self.price!r} {self.quote}"
        )

    @classmethod
    def from_line(cls, line: str) -> Order:
        """Parse a line written by :meth:`to_line`. Raises ``ValueError`` if it does not match."""
        m = _ORDER_RE.match(line.strip())
        if not m:
            raise ValueError(f"not a valid order line: {line!r}")
        return cls(
            side=Side(m["side"]),
            quantity=float(m["qty"]),
            price=float(m["price"]),
            base=m["base"],
            quote=m["quote"],
        )


def split_symbol(
    symbol: str, quotes: Iterable[str] = ("USDT", "USDC", "BUSD", "USD", "BTC", "ETH")
) -> tuple[str, str]:
    """Split an exchange symbol such as ``BTCUSDT`` into ``("BTC", "USDT")``."""
    for quote in quotes:
        if symbol.endswith(quote) and len(symbol) > len(quote):
            return symbol[: -len(quote)], quote
    return symbol, "USD"
