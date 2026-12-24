"""Draw the README's equity chart: both strategies on synthetic data, without and with fees.

Needs matplotlib (``pip install -e ".[plot]"``). Run from the repository root:

    python examples/plot_backtest.py
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from trading_framework.backtest import backtest
from trading_framework.engine import EngineConfig
from trading_framework.io import BookRecorder
from trading_framework.strategies import build_strategy
from trading_framework.synthetic import SyntheticConfig, generate_books

COLOURS = {"rsi": "#257de0", "imbalance": "#f47230"}
LABELS = {"rsi": "RSI", "imbalance": "Imbalance"}
FEES_BPS = (0.0, 10.0)
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"


def draw(out: Path) -> None:
    """Run the four backtests, print their final equity and save the chart to ``out``."""
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2), sharey=True, dpi=160)
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "synthetic.jsonl"
        BookRecorder(data).save_many(generate_books(SyntheticConfig()))
        for ax, fee in zip(axes, FEES_BPS, strict=True):
            for name, colour in COLOURS.items():
                summary, result = backtest(data, build_strategy(name), EngineConfig(fee_bps=fee))
                equity = [value for _, value in result.equity_curve]
                print(f"fee={fee:g}bp  {name:<10} final equity {summary.final_equity:+.4f}")
                ax.plot(equity, color=colour, lw=1.8, label=LABELS[name])
                ax.annotate(
                    f"{LABELS[name]} {summary.final_equity:+.2f}",
                    (len(equity) - 1, equity[-1]),
                    xytext=(6, 6 if name == "rsi" else -6),
                    textcoords="offset points",
                    va="center",
                    fontsize=9,
                    color=INK,
                )
            ax.set_title(
                "No fees" if fee == 0 else f"{fee:g} bp fee per fill",
                loc="left",
                fontsize=11,
                color=INK,
            )
            ax.axhline(0, color=MUTED, lw=0.8)
            ax.grid(axis="y", color=GRID, lw=0.8)
            ax.set_axisbelow(True)
            ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
            ax.tick_params(colors=MUTED, length=0, labelsize=9)
            ax.set_xlabel("Order-book snapshot", fontsize=9, color=MUTED)
            ax.margins(x=0.02)
    axes[0].set_ylabel("Mark-to-market equity (USDT)", fontsize=9, color=MUTED)
    axes[0].legend(frameon=False, fontsize=9, labelcolor=INK, loc="lower left")
    fig.suptitle(
        "Fees erase the RSI strategy's gains (simulated data, seed 7, 0.001 BTC per order)",
        x=0.01,
        ha="left",
        fontsize=12.5,
        color=INK,
    )
    fig.tight_layout(w_pad=3)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    print(f"wrote {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Draw the README's equity chart.")
    parser.add_argument("--out", type=Path, default=Path("docs/figures/equity.png"))
    draw(parser.parse_args().out)
