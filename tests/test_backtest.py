from __future__ import annotations

import pytest

from conftest import EXAMPLE_FILE
from trading_framework.backtest import backtest, format_table, max_drawdown, summarize
from trading_framework.engine import EngineConfig, RunResult
from trading_framework.io import BookRecorder
from trading_framework.portfolio import Trade
from trading_framework.strategies import ImbalanceStrategy, RSIStrategy
from trading_framework.synthetic import SyntheticConfig, generate_books


@pytest.mark.parametrize(
    ("curve", "expected"),
    [
        ([], 0.0),
        ([1, 2, 3], 0.0),
        ([0, -2, -1], 2.0),  # peak is the starting equity of 0
        ([0, 5, 1, 6, 0, 3], 6.0),
        ([3, 2, 10, 9], 1.0),
    ],
)
def test_max_drawdown(curve, expected):
    assert max_drawdown(curve) == expected


def test_summarize_counts_and_rates():
    result = RunResult(
        strategy="s",
        n_updates=10,
        trades=[Trade(1, 100, 110), Trade(1, 100, 95), Trade(1, 100, 101)],
        equity_curve=[(None, x) for x in (0, 10, 5, 6)],
        realised_pnl=6.0,
    )
    s = summarize(result)
    assert s.n_round_trips == 3
    assert s.hit_rate == pytest.approx(2 / 3)
    assert s.avg_trade_pnl == pytest.approx(2.0)
    assert s.max_drawdown == 5.0
    assert s.final_equity == 6.0


def test_summarize_no_trades():
    s = summarize(RunResult(strategy="s"))
    assert s.hit_rate is None and s.avg_trade_pnl is None and s.max_drawdown == 0.0
    assert "n/a" in format_table([s])


@pytest.fixture(scope="module")
def synthetic_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("data") / "synthetic.jsonl"
    BookRecorder(path).save_many(generate_books(SyntheticConfig(n=1_500, seed=3)))
    return path


@pytest.mark.parametrize("make", [RSIStrategy, ImbalanceStrategy])
def test_backtest_is_deterministic_and_consistent(synthetic_file, make):
    s1, r1 = backtest(synthetic_file, make())
    s2, _ = backtest(synthetic_file, make())
    assert s1 == s2
    assert s1.n_updates == 1_500
    assert s1.realised_pnl == pytest.approx(sum(t.pnl for t in r1.trades))
    assert len(r1.orders) == 2 * s1.n_round_trips + (1 if s1.open_position else 0)


def test_fees_reduce_pnl_by_exact_amount(synthetic_file):
    s0, r0 = backtest(synthetic_file, RSIStrategy(), EngineConfig(fee_bps=0))
    s1, _ = backtest(synthetic_file, RSIStrategy(), EngineConfig(fee_bps=5))
    fees = sum(t.quantity * (t.entry_price + t.exit_price) for t in r0.trades) * 5e-4
    assert s0.realised_pnl - s1.realised_pnl == pytest.approx(fees)


def test_backtest_runs_on_recorded_binance_sample():
    s, _ = backtest(EXAMPLE_FILE, RSIStrategy())
    assert s.n_updates == 93
