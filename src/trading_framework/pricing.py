"""Reference prices and order-book features computed from a single snapshot."""

from __future__ import annotations

from trading_framework.models import OrderBook


def mid_price(book: OrderBook) -> float:
    """Mid price, ``(best_bid + best_ask) / 2``."""
    return (book.best_bid.price + book.best_ask.price) / 2.0


def spread(book: OrderBook) -> float:
    """Quoted spread, ``best_ask - best_bid``."""
    return book.best_ask.price - book.best_bid.price


def vwmp(book: OrderBook, levels: int = 5) -> float:
    """Volume-weighted mid price over the first ``levels`` levels.

    For each level ``i`` (paired bid/ask):

        level_mid_i = (bid_i.price + ask_i.price) / 2
        weight_i    = bid_i.quantity + ask_i.quantity
        VWMP        = sum(level_mid_i * weight_i) / sum(weight_i)

    Raises:
        ValueError: if a side is empty, ``levels`` is not positive, or total volume is zero.
    """
    if levels <= 0:
        raise ValueError("levels must be positive")
    _ = (book.best_bid, book.best_ask)  # raises if either side is empty
    depth = min(len(book.bids), len(book.asks), levels)
    num = 0.0
    den = 0.0
    for bid, ask in zip(book.bids[:depth], book.asks[:depth], strict=True):
        w = bid.quantity + ask.quantity
        num += (bid.price + ask.price) / 2.0 * w
        den += w
    if den == 0.0:
        raise ValueError("total volume across selected levels is zero")
    return num / den


def microprice(book: OrderBook) -> float:
    """Top-of-book microprice: the touch prices weighted by the *opposite* side's size.

    ``(bid * ask_qty + ask * bid_qty) / (bid_qty + ask_qty)``. It leans towards the ask
    when bid size dominates, i.e. towards where the next trade is more likely to print.
    """
    bid, ask = book.best_bid, book.best_ask
    total = bid.quantity + ask.quantity
    if total == 0.0:
        raise ValueError("top-of-book volume is zero")
    return (bid.price * ask.quantity + ask.price * bid.quantity) / total


def depth_imbalance(book: OrderBook, levels: int = 5) -> float:
    """Signed depth imbalance in ``[-1, 1]`` over the first ``levels`` levels of each side.

    ``(sum bid_qty - sum ask_qty) / (sum bid_qty + sum ask_qty)``; positive means more resting
    bid volume.
    """
    if levels <= 0:
        raise ValueError("levels must be positive")
    bid_qty = sum(lvl.quantity for lvl in book.bids[:levels])
    ask_qty = sum(lvl.quantity for lvl in book.asks[:levels])
    total = bid_qty + ask_qty
    if total == 0.0:
        raise ValueError("total volume across selected levels is zero")
    return (bid_qty - ask_qty) / total
