"""Command-line interface: ``python -m trading_framework <command>``.

Commands:
    live      stream Binance depth, trade the strategy on paper, optionally record the feed
    replay    run the same pipeline over a recorded JSON-lines file
    backtest  compare strategies on a recorded file and print summary statistics
    pnl       recompute realised PnL from an order log
    generate  write a deterministic synthetic order-book file
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from trading_framework.backtest import backtest, format_table, summarize
from trading_framework.engine import EngineConfig, RunResult, TickEvent, run
from trading_framework.feeds import BinanceFeed, FileReplay
from trading_framework.feeds.base import MarketDataSource
from trading_framework.io import BookRecorder, OrderLog, read_orders
from trading_framework.portfolio import realised_pnl
from trading_framework.strategies import STRATEGIES, Strategy, build_strategy
from trading_framework.synthetic import SyntheticConfig, generate_books

DEFAULT_ORDERS = Path("outputs/orders.txt")


def _add_strategy_args(p: argparse.ArgumentParser, multiple: bool = False) -> None:
    if multiple:
        p.add_argument(
            "--strategy",
            nargs="+",
            choices=sorted(STRATEGIES),
            default=sorted(STRATEGIES),
            help="strategies to compare (default: all)",
        )
    else:
        p.add_argument("--strategy", choices=sorted(STRATEGIES), default="rsi")
    g = p.add_argument_group("RSI strategy")
    g.add_argument("--rsi-period", type=int, default=14)
    g.add_argument("--rsi-buy", type=float, default=30.0, help="buy when RSI < this")
    g.add_argument("--rsi-sell", type=float, default=70.0, help="sell when RSI > this")
    g.add_argument("--rsi-price", choices=["mid", "vwmp"], default="mid")
    g = p.add_argument_group("imbalance strategy")
    g.add_argument("--imb-levels", type=int, default=5)
    g.add_argument("--imb-span", type=int, default=10)
    g.add_argument("--imb-entry", type=float, default=0.3)
    g.add_argument("--imb-exit", type=float, default=0.0)
    g = p.add_argument_group("execution")
    g.add_argument("--qty", type=float, default=0.001, help="order size in base asset")
    g.add_argument("--fill", choices=["touch", "mid"], default="touch")
    g.add_argument("--fee-bps", type=float, default=0.0)
    g.add_argument("--max-updates", type=int, default=None)


def _strategy_from_args(name: str, args: argparse.Namespace) -> Strategy:
    if name == "rsi":
        return build_strategy(
            "rsi",
            period=args.rsi_period,
            buy_below=args.rsi_buy,
            sell_above=args.rsi_sell,
            price=args.rsi_price,
        )
    return build_strategy(
        "imbalance",
        levels=args.imb_levels,
        span=args.imb_span,
        entry=args.imb_entry,
        exit=args.imb_exit,
    )


def _config_from_args(args: argparse.Namespace) -> EngineConfig:
    return EngineConfig(
        quantity=args.qty, fill=args.fill, fee_bps=args.fee_bps, max_updates=args.max_updates
    )


def _printer(every: int) -> Callable[[TickEvent], None]:
    def on_tick(ev: TickEvent) -> None:
        if ev.order is not None:
            line = f"#{ev.n:>6}  {ev.signal.value:<4}  {ev.order.to_line()}"
            if ev.trade is not None:
                line += f"   trade PnL {ev.trade.pnl:+.6f}"
            print(line)
        elif every and ev.n % every == 0:
            state = "  ".join(
                f"{k}={'warming up' if v is None else f'{v:.3f}'}" for k, v in ev.state.items()
            )
            pos = "LONG" if ev.position else "flat"
            print(f"#{ev.n:>6}  mid={ev.mid:,.2f}  {state}  {pos}  equity={ev.equity:+.6f}")

    return on_tick


def _print_summary(result: RunResult, orders_path: Path) -> None:
    s = summarize(result)
    print("-" * 72)
    print(f"strategy        {s.strategy}")
    print(f"updates         {s.n_updates}")
    print(f"orders          {len(result.orders)}  (round trips: {s.n_round_trips})")
    print(f"realised PnL    {s.realised_pnl:+.6f}")
    print(f"open position   {s.open_position:g}")
    if result.orders:
        print(f"orders written  {orders_path}")


async def _run_pipeline(
    source: MarketDataSource,
    args: argparse.Namespace,
    strategy: Strategy,
    result: RunResult,
    recorder: BookRecorder | None = None,
) -> None:
    print(f"strategy: {strategy.describe()}   fill={args.fill}  qty={args.qty:g}")
    await run(
        source,
        strategy,
        _config_from_args(args),
        order_log=OrderLog(args.orders),
        recorder=recorder,
        on_tick=_printer(args.print_every),
        result=result,
    )


def _has_content(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def cmd_live(args: argparse.Namespace) -> int:
    """Paper-trade on the live Binance feed until Ctrl+C or ``--max-updates``."""
    if args.record and args.record.resolve() == args.orders.resolve():
        raise ValueError("--record and --orders must be different files")
    if args.record and not args.overwrite and _has_content(args.record):
        raise FileExistsError(
            f"{args.record} already holds a recording; use another name or pass --overwrite"
        )
    recorder = BookRecorder(args.record) if args.record else None
    source = BinanceFeed(args.symbol, depth=args.depth)
    print(f"connecting to {source.config.url}  (Ctrl+C to stop)")
    strategy = _strategy_from_args(args.strategy, args)
    result = RunResult(strategy=strategy.describe())
    try:
        asyncio.run(_run_pipeline(source, args, strategy, result, recorder))
    except KeyboardInterrupt:
        print("\nstopped by user")
    finally:  # also after a lost connection: the session so far is still worth reporting
        if result.n_updates:
            _print_summary(result, args.orders)
            if recorder:
                print(f"feed recorded   {recorder.path}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """Run the pipeline over a recorded file."""
    strategy = _strategy_from_args(args.strategy, args)
    result = RunResult(strategy=strategy.describe())
    asyncio.run(_run_pipeline(FileReplay(args.file), args, strategy, result))
    _print_summary(result, args.orders)
    return 0


def cmd_backtest(args: argparse.Namespace) -> int:
    """Compare strategies on a recorded file."""
    config = _config_from_args(args)
    summaries = [
        backtest(args.file, _strategy_from_args(name, args), config)[0] for name in args.strategy
    ]
    print(
        f"file={args.file}  fill={config.fill}  qty={config.quantity:g}  fee={config.fee_bps:g}bp"
    )
    print(format_table(summaries))
    return 0


def cmd_pnl(args: argparse.Namespace) -> int:
    """Print realised PnL of an order log."""
    print(f"{realised_pnl(read_orders(args.orders_file), fee_bps=args.fee_bps):+.6f}")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    """Write a synthetic order-book file."""
    cfg = SyntheticConfig(n=args.n, seed=args.seed, start_price=args.start_price)
    n = BookRecorder(args.out).save_many(generate_books(cfg))
    print(f"wrote {n} snapshots to {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construct the argument parser."""
    parser = argparse.ArgumentParser(
        prog="python -m trading_framework",
        description="Order-book trading pipeline: live feed, replay, backtest.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log skipped records")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("live", help="paper-trade the live Binance depth stream")
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--depth", type=int, choices=[5, 10, 20], default=5)
    p.add_argument("--record", type=Path, help="also record snapshots to this .jsonl file")
    p.add_argument("--overwrite", action="store_true", help="replace an existing recording")
    p.add_argument("--orders", type=Path, default=DEFAULT_ORDERS)
    p.add_argument("--print-every", type=int, default=10)
    _add_strategy_args(p)
    p.set_defaults(func=cmd_live)

    p = sub.add_parser("replay", help="run the pipeline over a recorded file")
    p.add_argument("file", type=Path)
    p.add_argument("--orders", type=Path, default=DEFAULT_ORDERS)
    p.add_argument("--print-every", type=int, default=0)
    _add_strategy_args(p)
    p.set_defaults(func=cmd_replay)

    p = sub.add_parser("backtest", help="compare strategies on a recorded file")
    p.add_argument("file", type=Path)
    _add_strategy_args(p, multiple=True)
    p.set_defaults(func=cmd_backtest)

    p = sub.add_parser("pnl", help="realised PnL from an order log")
    p.add_argument("orders_file", type=Path)
    p.add_argument("--fee-bps", type=float, default=0.0)
    p.set_defaults(func=cmd_pnl)

    p = sub.add_parser("generate", help="write deterministic synthetic order books")
    p.add_argument("--out", type=Path, default=Path("data/synthetic.jsonl"))
    p.add_argument("-n", type=int, default=SyntheticConfig.n)
    p.add_argument("--seed", type=int, default=SyntheticConfig.seed)
    p.add_argument("--start-price", type=float, default=SyntheticConfig.start_price)
    p.set_defaults(func=cmd_generate)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.WARNING if args.verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args)
    except (OSError, ValueError) as exc:  # missing file, lost connection, bad parameter
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
