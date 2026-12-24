"""Persistence: recording order-book snapshots and the order log."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from trading_framework.models import Order, OrderBook


def _prepare(path: Path, overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        path.write_text("", encoding="utf-8")


class BookRecorder:
    """Append order-book snapshots to a JSON-lines file (one snapshot per line).

    The output is exactly what :class:`trading_framework.feeds.FileReplay` reads, so a live
    session can be recorded and replayed later through the same pipeline.

    With ``overwrite``, an existing file is replaced when the first snapshot is saved, not
    before, so a session that never gets data does not destroy an earlier recording.
    """

    def __init__(self, path: str | Path, overwrite: bool = True) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._mode = "w" if overwrite else "a"

    def save(self, book: OrderBook) -> None:
        """Append one snapshot."""
        with self.path.open(self._mode, encoding="utf-8") as fh:
            self._mode = "a"
            fh.write(json.dumps(book.to_dict(), separators=(",", ":")) + "\n")

    def save_many(self, books: Iterable[OrderBook]) -> int:
        """Append many snapshots; returns the number written."""
        n = 0
        with self.path.open(self._mode, encoding="utf-8") as fh:
            self._mode = "a"
            for book in books:
                fh.write(json.dumps(book.to_dict(), separators=(",", ":")) + "\n")
                n += 1
        return n


class OrderLog:
    """Human-readable order log, one :meth:`Order.to_line` per line."""

    def __init__(self, path: str | Path, overwrite: bool = True) -> None:
        self.path = Path(path)
        _prepare(self.path, overwrite)

    def save(self, order: Order) -> None:
        """Append one order."""
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(order.to_line() + "\n")

    def load(self) -> list[Order]:
        """Read all orders back."""
        return read_orders(self.path)


def read_orders(path: str | Path) -> list[Order]:
    """Parse an order log. Raises ``ValueError`` naming the first malformed line."""
    orders = []
    with Path(path).open(encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                orders.append(Order.from_line(line))
            except ValueError as exc:
                raise ValueError(f"{path}:{line_no}: {exc}") from None
    return orders
