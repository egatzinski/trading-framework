"""Pluggable strategies and a small registry used by the CLI."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from trading_framework.strategies.base import Signal, Strategy
from trading_framework.strategies.imbalance import ImbalanceStrategy
from trading_framework.strategies.rsi import RSIStrategy

STRATEGIES: dict[str, Callable[..., Strategy]] = {
    RSIStrategy.name: RSIStrategy,
    ImbalanceStrategy.name: ImbalanceStrategy,
}


def build_strategy(name: str, **params: Any) -> Strategy:
    """Instantiate a registered strategy by name with keyword parameters."""
    try:
        factory = STRATEGIES[name]
    except KeyError:
        raise ValueError(f"unknown strategy {name!r}; choose from {sorted(STRATEGIES)}") from None
    return factory(**params)


__all__ = ["STRATEGIES", "ImbalanceStrategy", "RSIStrategy", "Signal", "Strategy", "build_strategy"]
