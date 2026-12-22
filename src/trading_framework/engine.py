"""The event loop: source -> pricing -> strategy -> orders -> portfolio.

Live trading, file replay and backtests all go through :func:`run`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from trading_framework.feeds.base import MarketDataSource
from trading_framework.io import BookRecorder, OrderLog
from trading_framework.models import Order, OrderBook, Side, split_symbol
from trading_framework.portfolio import Portfolio, Trade
from trading_framework.pricing import mid_price
from trading_framework.strategies.base import Signal, Strategy

FillModel = Literal["mid", "touch"]


@dataclass(frozen=True)
class EngineConfig:
    """Execution settings.

    Attributes:
        quantity: base-asset quantity per order.
        fill: ``"touch"`` fills buys at the best ask and sells at the best bid (pays the
            spread); ``"mid"`` fills at the mid price (optimistic, no spread cost).
        fee_bps: proportional fee per fill, in basis points.
        max_updates: stop after this many snapshots (``None`` = run until the source ends).
    """

    quantity: float = 0.001
    fill: FillModel = "touch"
    fee_bps: float = 0.0
    max_updates: int | None = None

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if self.fill not in ("mid", "touch"):
            raise ValueError("fill must be 'mid' or 'touch'")


@dataclass(frozen=True)
class TickEvent:
    """Passed to the optional ``on_tick`` callback after each processed snapshot."""

    n: int
    book: OrderBook
    mid: float
    signal: Signal
    order: Order | None
    trade: Trade | None
    position: float
    equity: float
    state: dict[str, float | None]


@dataclass
class RunResult:
    """Everything produced by a run."""

    strategy: str
    n_updates: int = 0
    n_invalid: int = 0
    orders: list[Order] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    equity_curve: list[tuple[datetime, float]] = field(default_factory=list)
    realised_pnl: float = 0.0
    open_position: float = 0.0


def fill_price(book: OrderBook, side: Side, model: FillModel) -> float:
    """Simulated execution price for a marketable order of ``side``."""
    if model == "mid":
        return mid_price(book)
    return book.best_ask.price if side is Side.BUY else book.best_bid.price


async def run(
    source: MarketDataSource,
    strategy: Strategy,
    config: EngineConfig | None = None,
    *,
    order_log: OrderLog | None = None,
    recorder: BookRecorder | None = None,
    on_tick: Callable[[TickEvent], None] | None = None,
    result: RunResult | None = None,
) -> RunResult:
    """Drive ``strategy`` over ``source`` and return the resulting orders, trades and equity.

    Invalid (empty or crossed) snapshots are recorded if a recorder is given but are not
    traded on. The source is always disconnected, including on cancellation (Ctrl+C).

    Pass an empty ``result`` to keep access to what happened if the run is cancelled or the
    source fails: it is filled in place and its totals are final once this function exits.
    """
    config = config or EngineConfig()
    portfolio = Portfolio(fee_bps=config.fee_bps)
    result = result if result is not None else RunResult(strategy=strategy.describe())

    await source.connect()
    try:
        async for book in source.stream():
            if config.max_updates is not None and result.n_updates >= config.max_updates:
                break
            result.n_updates += 1
            if recorder is not None:
                recorder.save(book)
            if not book.is_valid():
                result.n_invalid += 1
                continue

            mid = mid_price(book)
            signal = strategy.on_book(book, portfolio.position)
            order: Order | None = None
            trade: Trade | None = None
            if signal is not Signal.HOLD:
                side = Side.BUY if signal is Signal.BUY else Side.SELL
                base, quote = split_symbol(book.symbol)
                order = Order(
                    side=side,
                    quantity=config.quantity,
                    price=fill_price(book, side, config.fill),
                    base=base,
                    quote=quote,
                    timestamp=book.timestamp,
                )
                trade = portfolio.apply(order)
                result.orders.append(order)
                if order_log is not None:
                    order_log.save(order)

            equity = portfolio.equity(mid)
            result.equity_curve.append((book.timestamp, equity))
            if on_tick is not None:
                on_tick(
                    TickEvent(
                        n=result.n_updates,
                        book=book,
                        mid=mid,
                        signal=signal,
                        order=order,
                        trade=trade,
                        position=portfolio.position,
                        equity=equity,
                        state=strategy.state(),
                    )
                )
    finally:
        result.trades = list(portfolio.trades)
        result.realised_pnl = portfolio.realised_pnl
        result.open_position = portfolio.position
        await source.disconnect()
    return result
