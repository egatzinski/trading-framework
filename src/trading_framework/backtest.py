"""Backtest summary statistics over a replayed run."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from trading_framework.engine import EngineConfig, RunResult, run
from trading_framework.feeds.replay import FileReplay
from trading_framework.strategies.base import Strategy


@dataclass(frozen=True)
class BacktestSummary:
    """Headline statistics of one strategy run.

    PnL and drawdown are in quote currency (e.g. USDT) for the configured order size.
    ``max_drawdown`` is measured on the mark-to-market equity curve (open positions marked at
    mid every tick), so it captures losses on positions that were never closed.
    """

    strategy: str
    n_updates: int
    n_round_trips: int
    hit_rate: float | None
    realised_pnl: float
    avg_trade_pnl: float | None
    max_drawdown: float
    final_equity: float
    open_position: float


def max_drawdown(equity: Sequence[float]) -> float:
    """Largest peak-to-trough decline of an equity curve, returned as a non-negative number.

    The running peak starts at 0 (the equity before the first trade).
    """
    peak = 0.0
    worst = 0.0
    for value in equity:
        peak = max(peak, value)
        worst = max(worst, peak - value)
    return worst


def summarize(result: RunResult) -> BacktestSummary:
    """Compute :class:`BacktestSummary` from a :class:`RunResult`."""
    pnls = [t.pnl for t in result.trades]
    equity = [e for _, e in result.equity_curve]
    n = len(pnls)
    return BacktestSummary(
        strategy=result.strategy,
        n_updates=result.n_updates,
        n_round_trips=n,
        hit_rate=sum(p > 0 for p in pnls) / n if n else None,
        realised_pnl=result.realised_pnl,
        avg_trade_pnl=sum(pnls) / n if n else None,
        max_drawdown=max_drawdown(equity),
        final_equity=equity[-1] if equity else 0.0,
        open_position=result.open_position,
    )


def backtest(
    path: str | Path, strategy: Strategy, config: EngineConfig | None = None
) -> tuple[BacktestSummary, RunResult]:
    """Replay ``path`` through ``strategy`` synchronously and summarise the run."""
    result = asyncio.run(run(FileReplay(path), strategy, config))
    return summarize(result), result


def format_table(summaries: Sequence[BacktestSummary]) -> str:
    """Render summaries as a fixed-width text table (also valid GitHub markdown)."""

    def fmt(x: float | None, spec: str) -> str:
        return "n/a" if x is None else format(x, spec)

    header = (
        "| strategy | ticks | round trips | hit rate | realised PnL | avg trade | "
        "max drawdown | final equity |"
    )
    lines = [header, "|" + "---|" * 8]
    for s in summaries:
        lines.append(
            f"| {s.strategy} | {s.n_updates} | {s.n_round_trips} | {fmt(s.hit_rate, '.1%')} | "
            f"{s.realised_pnl:+.4f} | {fmt(s.avg_trade_pnl, '+.4f')} | "
            f"{s.max_drawdown:.4f} | {s.final_equity:+.4f} |"
        )
    return "\n".join(lines)
