# trading-framework

[![CI](https://github.com/egatzinski/trading-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/egatzinski/trading-framework/actions/workflows/ci.yml)

A small, modular order-book trading pipeline in Python. It streams live Binance depth snapshots
(or replays recorded ones), computes reference prices and book features, runs a pluggable
strategy, simulates fills, logs orders and tracks realised PnL. A backtest command compares
strategies on recorded data.

Live trading, replay and backtests all go through **one** engine loop, so a strategy behaves the
same on recorded data as it does on the live feed. A test checks this: it records a run and
replays it, and the orders and equity curve must match exactly.

Orders are simulated only. Nothing is ever sent to an exchange.

![Equity of the RSI and imbalance strategies on simulated data, without fees and with a 10 bp fee per fill](docs/figures/equity.png)

*Backtest output on simulated order books, built to favour RSI before costs. A 10 bp fee per fill
turns the gain into a loss. This run (seed 7) is a lucky one for RSI: over 200 seeds its median
gain before fees is about half as large; see [Results](#results).*

## Architecture

```mermaid
flowchart LR
    subgraph Sources["MarketDataSource (protocol)"]
        B[BinanceFeed<br/>websocket depth5@1000ms]
        R[FileReplay<br/>JSON lines]
    end
    B -->|OrderBook| E
    R -->|OrderBook| E
    B -. optional .-> REC[BookRecorder<br/>.jsonl] -.-> R

    subgraph E[engine.run]
        P[pricing<br/>mid · VWMP · microprice · imbalance] --> S
        S[Strategy.on_book<br/>RSI · Imbalance] -->|Signal| X[fill model<br/>touch or mid, fees]
        X -->|Order| PF[Portfolio<br/>position · realised PnL · equity]
    end
    X --> OL[OrderLog<br/>orders.txt]
    PF --> BT[backtest.summarize<br/>PnL · hit rate · max DD]
    OL --> PNL[pnl command<br/>recomputes PnL from the log]
```

| Module | Responsibility |
|---|---|
| `models.py` | Immutable `OrderBook` / `PriceLevel` snapshots, `Order` with an exact round-trip text format |
| `feeds/` | `MarketDataSource` protocol; `BinanceFeed` (live websocket) and `FileReplay` (JSON lines) |
| `pricing.py` | mid, spread, volume-weighted mid (VWMP), microprice, depth imbalance |
| `indicators.py` | streaming RSI and EMA (O(1) memory per tick) |
| `strategies/` | `Strategy` interface + `RSIStrategy` and `ImbalanceStrategy`, registry for the CLI |
| `portfolio.py` | long-only single position, fees, realised PnL, mark-to-market equity |
| `engine.py` | the event loop shared by live, replay and backtest |
| `backtest.py` | round trips, hit rate, average trade, max drawdown on the mark-to-market curve |
| `synthetic.py` | seeded order-book generator for demos and tests |
| `cli.py` | `live`, `replay`, `backtest`, `pnl`, `generate` |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt && pip install -e .

# replay the recorded Binance sample (93 BTCUSDT snapshots)
python -m trading_framework replay examples/btcusdt_sample.jsonl
python -m trading_framework pnl outputs/orders.txt     # recompute PnL from the order log

# generate deterministic synthetic data and compare strategies
python -m trading_framework generate                    # -> data/synthetic.jsonl (seed 7)
python -m trading_framework backtest data/synthetic.jsonl --fee-bps 10

# paper-trade the live feed (public stream, no API key), recording it for later replay
python -m trading_framework live --record data/btc_live.jsonl --max-updates 600

pytest                                                  # 94 tests, no network needed
```

Every command takes `--help`. Strategy parameters (`--rsi-period`, `--rsi-buy`, `--rsi-sell`,
`--rsi-price mid|vwmp`, `--imb-levels`, `--imb-span`, `--imb-entry`, `--imb-exit`) and
execution settings (`--qty`, `--fill touch|mid`, `--fee-bps`, `--max-updates`) are shared by
`live`, `replay` and `backtest`.

## Pricing and signals

- **Mid**: `(best_bid + best_ask) / 2`.
- **VWMP** over the first *N* paired levels: `Σ level_midᵢ·(bid_qtyᵢ + ask_qtyᵢ) / Σ(bid_qtyᵢ + ask_qtyᵢ)`.
- **Microprice**: `(bid·ask_qty + ask·bid_qty) / (bid_qty + ask_qty)`. It leans towards the side with less resting volume.
- **Depth imbalance**: `(Σ bid_qty − Σ ask_qty) / (Σ bid_qty + Σ ask_qty)` ∈ [−1, 1].
- **RSI** (simple-average form) over the last *n* reference-price changes: `100 − 100/(1 + avg_gain/avg_loss)`.
  It emits nothing until *n + 1* prices have been seen.

**Strategies** are long-only with at most one position. They decide; the portfolio holds the position.

| Strategy | Enter (when flat) | Exit (when long) |
|---|---|---|
| `rsi` | RSI(14) on mid or VWMP < 30 | RSI > 70 |
| `imbalance` | EMA(10) of 5-level depth imbalance > 0.3 | EMA < 0.0 (hysteresis limits churn) |

To add a strategy, subclass `Strategy`, implement `on_book(book, position) -> Signal`, and
register it in `strategies/__init__.py`.

**Execution model.** `--fill touch` (the default) buys at the best ask and sells at the best
bid, so every round trip pays the spread. `--fill mid` is the optimistic alternative. An
optional proportional fee is charged on each fill. Top-of-book size and queue position are not
modelled: the order size is assumed to be small relative to the touch.

## Results

These are actual outputs of the commands above (order size 0.001 BTC; PnL and drawdown in USDT).

**Synthetic data:** `generate` (2,000 ticks, seed 7), then `backtest`, touch fills, no fees:

| strategy | ticks | round trips | hit rate | realised PnL | avg trade | max drawdown | final equity |
|---|---|---|---|---|---|---|---|
| imbalance(levels=5, span=10, entry>0.3, exit<0) | 2000 | 20 | 45.0% | -0.1760 | -0.0088 | 0.3677 | -0.1837 |
| rsi(period=14, buy<30, sell>70, price=mid) | 2000 | 31 | 87.1% | +0.8793 | +0.0284 | 0.1414 | +0.8850 |

Same data with `--fee-bps 10` (a typical retail taker fee, charged on both legs):

| strategy | ticks | round trips | hit rate | realised PnL | avg trade | max drawdown | final equity |
|---|---|---|---|---|---|---|---|
| imbalance(levels=5, span=10, entry>0.3, exit<0) | 2000 | 20 | 0.0% | -1.7765 | -0.0888 | 1.8298 | -1.8241 |
| rsi(period=14, buy<30, sell>70, price=mid) | 2000 | 31 | 3.2% | -1.6014 | -0.0517 | 1.6413 | -1.6356 |

The chart at the top plots these four runs. To redraw it, run `pip install -e ".[plot]"` and then
`python examples/plot_backtest.py`.

How to read this:

- **The synthetic data is designed to check the pipeline, not to find alpha.** Its price is a
  mean-reverting (Ornstein–Uhlenbeck) deviation around a random walk, so a contrarian RSI rule
  wins *by construction*. Book sizes are generated independently of price, so the imbalance
  strategy has *no* edge by construction: here it loses a little.
- **Seed 7 flatters RSI.** Over seeds 0–199, RSI's final equity before fees has a median of +0.46
  (range -0.05 to +1.03, positive on 198 seeds), and only 5 other seeds match seed 7. With the
  10 bp fee it loses on all 200 (median -1.50). Imbalance has a median of +0.01 before fees and
  also loses on all 200 after them.
- **Costs dominate.** On seed 7, RSI's gross edge is about 0.028 USDT per 0.001 BTC round trip, roughly
  7 bp of a ~40k price (about 5 bp on average over the 200 seeds). A 10 bp fee on each leg costs ~20 bp per round trip, so an 87% hit rate
  turns into a 3% hit rate. High-frequency signals on a single asset need maker rebates or a
  much larger edge.
- Synthetic spreads are 1–5 cents, so touch versus mid fills barely move the result here
  (+0.8801 vs +0.8793 for RSI).

**Recorded Binance sample:** `backtest examples/btcusdt_sample.jsonl` (93 snapshots, about 1.5 minutes):

| strategy | ticks | round trips | hit rate | realised PnL | avg trade | max drawdown | final equity |
|---|---|---|---|---|---|---|---|
| imbalance(levels=5, span=10, entry>0.3, exit<0) | 93 | 2 | 100.0% | +0.1125 | +0.0562 | 0.0145 | +0.1125 |
| rsi(period=14, buy<30, sell>70, price=mid) | 93 | 1 | 100.0% | +0.0108 | +0.0108 | 0.0169 | +0.0108 |

Three trades over 90 seconds are anecdotes, not evidence. This file exists so the replay path
runs on real exchange data out of the box. Record a longer session with `live --record` for
anything more.

## Design notes

- **One code path.** The engine depends only on the `MarketDataSource` protocol, so tests drive
  it with an in-memory list, and the CLI drives it with a websocket or a file.
- **Strategies don't own positions.** The portfolio does, and it rejects impossible sequences
  (sell when flat, double buy). A strategy bug therefore fails loudly instead of corrupting PnL.
- **Auditable PnL.** The order log uses an exact round-trip price format (`repr`), and
  `pnl outputs/orders.txt` recomputes realised PnL independently of the engine. A test asserts
  that the two agree.
- **Recordings are safe by default.** `live --record` refuses to replace an existing recording unless
  you pass `--overwrite`.
- **Bad data is skipped, not fatal.** Malformed or crossed snapshots are counted and skipped,
  so one bad message does not kill a live session.
- **Live sessions survive disconnects.** The feed reconnects with exponential backoff, and Ctrl+C
  or a lost connection still prints the session summary.
- **Drawdown on mark-to-market equity**, not just closed trades, so losses on a position that
  is still open show up.

## Limitations

Long-only, a single position and a fixed order size. Fills are instantaneous at the touch with
no queue, latency or market-impact model. RSI uses simple rather than Wilder smoothing.
Replay does not pace snapshots to wall-clock time. The live feed reconnects after a dropped
connection, but the snapshots missed in between are gone and indicators carry on across the gap.

## Data

`examples/btcusdt_sample.jsonl` holds 93 public BTCUSDT depth-5 snapshots, recorded from
Binance's public market-data websocket with this tool. `data/` and `outputs/` are git-ignored;
regenerate them with the commands above.

## License

MIT. See [LICENSE](LICENSE).
