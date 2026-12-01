"""Deterministic synthetic order-book generator for demos and tests.

The price is a mean-reverting (Ornstein-Uhlenbeck) deviation around a slowly drifting random
walk, with occasional jumps. Level sizes are random with a persistent bid/ask skew.

Know what this data rewards before reading a backtest on it: the OU component means a
contrarian strategy (e.g. RSI) profits *by construction*, while the size skew is generated
independently of price, so a depth-imbalance strategy has *no* edge by construction. That makes
it a useful sanity check of the pipeline, and says nothing about real markets.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from trading_framework.models import OrderBook, PriceLevel


@dataclass(frozen=True)
class SyntheticConfig:
    """Generator parameters (prices in quote currency, volatilities per tick)."""

    n: int = 2_000
    seed: int = 7
    symbol: str = "BTCUSDT"
    start_price: float = 40_000.0
    start_time: datetime = datetime(2024, 1, 1, tzinfo=UTC)
    interval_s: float = 1.0
    depth: int = 5
    tick_size: float = 0.01
    anchor_vol_bps: float = 1.0
    ou_vol_bps: float = 2.0
    ou_reversion: float = 0.05
    jump_prob: float = 0.005
    jump_bps: float = 15.0
    max_spread_ticks: int = 5


def generate_books(cfg: SyntheticConfig | None = None) -> Iterator[OrderBook]:
    """Yield ``cfg.n`` order-book snapshots. Same config and seed give identical output."""
    cfg = cfg or SyntheticConfig()
    rng = random.Random(cfg.seed)
    log_anchor = math.log(cfg.start_price)
    deviation = 0.0
    skew = 0.0
    for i in range(cfg.n):
        log_anchor += rng.gauss(0.0, cfg.anchor_vol_bps * 1e-4)
        deviation += -cfg.ou_reversion * deviation + rng.gauss(0.0, cfg.ou_vol_bps * 1e-4)
        if rng.random() < cfg.jump_prob:
            deviation += rng.choice((-1.0, 1.0)) * cfg.jump_bps * 1e-4
        skew = 0.9 * skew + rng.gauss(0.0, 0.15)  # AR(1) size skew, unrelated to price

        mid = math.exp(log_anchor + deviation)
        half_spread = rng.randint(1, cfg.max_spread_ticks) * cfg.tick_size / 2.0
        best_bid = _round_tick(mid - half_spread, cfg.tick_size)
        best_ask = max(_round_tick(mid + half_spread, cfg.tick_size), best_bid + cfg.tick_size)

        bids, asks = [], []
        bid_px, ask_px = best_bid, best_ask
        for _ in range(cfg.depth):
            bids.append(PriceLevel(round(bid_px, 8), _size(rng, +skew)))
            asks.append(PriceLevel(round(ask_px, 8), _size(rng, -skew)))
            bid_px -= rng.randint(1, 3) * cfg.tick_size
            ask_px += rng.randint(1, 3) * cfg.tick_size

        yield OrderBook(
            symbol=cfg.symbol,
            bids=tuple(bids),
            asks=tuple(asks),
            timestamp=cfg.start_time + timedelta(seconds=i * cfg.interval_s),
        )


def _round_tick(price: float, tick: float) -> float:
    return round(round(price / tick) * tick, 8)


def _size(rng: random.Random, skew: float) -> float:
    return round(rng.lognormvariate(math.log(0.5) + skew, 0.8), 5)
