"""Replay order-book snapshots from a JSON-lines file."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path

from trading_framework.models import OrderBook

log = logging.getLogger(__name__)


class FileReplay:
    """Stream snapshots recorded by :class:`trading_framework.io.BookRecorder`.

    Each line is a JSON object with ``symbol``, ``timestamp`` (ISO-8601), ``bids`` and
    ``asks`` (lists of ``{"price", "quantity"}``). Malformed lines are skipped and counted
    in :attr:`skipped` so a single bad record does not abort a replay. Snapshots are emitted
    as fast as they are read; there is no wall-clock pacing.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.skipped = 0
        self._connected = False

    async def connect(self) -> None:
        """Check the file exists."""
        if not self.path.is_file():
            raise FileNotFoundError(f"replay file not found: {self.path}")
        self._connected = True

    async def disconnect(self) -> None:
        """No-op; the file handle is scoped to :meth:`stream`."""
        self._connected = False

    async def stream(self) -> AsyncIterator[OrderBook]:
        """Yield one :class:`OrderBook` per valid line."""
        if not self._connected:
            raise RuntimeError("not connected; call connect() first")
        with self.path.open(encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    book = OrderBook.from_dict(json.loads(line))
                except (ValueError, KeyError, TypeError) as exc:
                    self.skipped += 1
                    log.warning("skipping malformed line %d: %s", line_no, exc)
                    continue
                yield book
