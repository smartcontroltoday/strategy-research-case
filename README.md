# strategy-research-case

One simple trading strategy, tested so that the answer could be "no".

The strategy is a textbook one: EMA cross, RSI filter, ATR stop and target, on hourly gold. The interesting part is the
procedure around it:

1. Rules and pass criteria were committed **before** the first backtest ([SPEC_STRATEGY.md](SPEC_STRATEGY.md)).
2. The strategy was written **twice**, as a MetaTrader 5 expert advisor and in Python, and the two trade lists were
   reconciled trade by trade.
3. Costs, parameters and trade order were varied on the development period only.
4. The last six months were opened **once** per engine, by a program that logs every opening and refuses a second one.

## Result

Holdout, 2026-07-01 to 2026-12-31:

<!-- BEGIN verdict -->
| Criterion | MT5 | Python |
|---|---:|---:|
| Profit factor >= 1.15 | 1.0587 (FAIL) | 1.0580 (FAIL) |
| Maximum equity drawdown <= 20 % | 29.05 % (FAIL) | 29.51 % (FAIL) |
| At least 30 trades | 59 (pass) | 59 (pass) |

**Verdict: FAIL.**
<!-- END verdict -->

The period ended with a small profit (568.80 USD in MT5, 559.20 USD in Python) after a drawdown of 29 %. By the criteria
written in advance that is a failure, and it is reported as one.

Agreement of the two engines on the development period, 2024-01-01 to 2026-06-30:

<!-- BEGIN match -->
| Check | Result | Target |
|---|---:|---:|
| Trades in MT5 / Python | 242 / 242 |  |
| Matched by side and entry bar | 242 (100.00 %) | >= 95 % |
| Net profit MT5 / Python, USD | 3,369.81 / 3,324.64 |  |
| Net profit difference | -45.17 USD (1.34 %) | <= 5 % |
| Difference relative to MT5 gross profit | 0.14 % |  |
| Target met | yes |  |
<!-- END match -->

The full story, including two defects found by the comparison, is in [REPORT.md](REPORT.md). All tables in both files are
written by `uv run ema-case all`.

![Equity and drawdown on the development period](reports/charts/development_equity.png)

## Quick start

Needs [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/smartcontroltoday/strategy-research-case.git
cd strategy-research-case
uv run ema-case demo   # Python engine on a small synthetic data set
uv run ema-case all    # regenerate every chart and table of the report
```

`demo` prints:

```text
Synthetic random walk, 1500 H1 bars, 483 of them warm-up. There is no edge to find.
Look-ahead audit: passed (16 runs with a changed future)

                          trades     net USD      PF   max DD
no spread, no swap            20       63.40    1.10     3.1%
specified costs               21      144.80    1.23     2.4%
plus 0.50 slippage            21       79.80    1.11     2.5%

Trade list and equity: out/demo/results
```

The data is a random walk, so any profit here is luck; 21 trades prove nothing.

The broker's price data may not be redistributed. In a clean clone `all` rebuilds the reconciliation, profit factors, Monte
Carlo and verdict from the committed trade lists, draws all charts, and says which numbers it took from stored results
because they need the raw bars. With the data in place ([docs/DATA.md](docs/DATA.md)) it recomputes those too.

## How it works

```mermaid
flowchart LR
    S[SPEC_STRATEGY.md] --> EA[mql5/EmaRsiAtr.mq5]
    S --> PY[strategy.py<br/>indicators.py]
    EA --> T[MT5 Strategy Tester<br/>real ticks]
    T -- report --> R[mt5_report.py]
    T -- bars, spread,<br/>indicator values --> D[data.py]
    D --> PY
    PY -- signals via<br/>honest-backtester --> X[execution.py<br/>bid/ask fills, swap]
    X --> C[reconcile.py]
    R --> C
    X --> A[analysis.py]
    C --> V[REPORT.md<br/>charts, verdict]
    A --> V
    H[(holdout_log.jsonl)] --- T
    H --- X
```

| Path | Content |
|---|---|
| `mql5/` | the expert advisor; also exports bars and indicator values |
| `pine/` | the same rules for TradingView, used by the owner; not part of the comparison ([differences](docs/PINE.md)) |
| `src/ema_case/` | Python package |
| `reports/mt5/` | original tester reports |
| `reports/results/` | trade lists and derived numbers |
| `docs/SPEC_CLARIFICATIONS.md` | how ambiguous points were read, dated and committed before the runs |

## Design decisions

* **Indicators are bit-identical to MT5**, checked on every exported bar. Any difference in trades therefore comes from
  fills, not from signals.
* **Own fill rules on top of honest-backtester.** Its engine uses mid prices and one constant spread. This comparison
  needs bid bars, a spread per bar and levels measured from the fill. A property test replays random trades in both
  engines where the two models describe the same market.
* **The worse case is assumed** where an H1 bar does not show the order of events, for fills and for drawdown.
* **The verdict is code** (`verdict.py`). A disagreement between the engines on any criterion is a FAIL.

More in [ARCHITECTURE.md](ARCHITECTURE.md).

## Known limitations

* One symbol, one broker, one strategy, and a tester that fills instantly.
* Swap uses today's rates for the whole history.
* The holdout lock prevents accidents. It cannot stop somebody who edits the log, and git history is the only witness.
* The MT5 part runs on macOS under Wine with an existing installation. CI covers only the Python side.

## Development

```bash
uv run ruff format --check . && uv run ruff check .
uv run mypy
uv run pytest
uv run python tools/mutation_check.py   # breaks the code on purpose; every break must be caught
```

## License

MIT. Research example, not financial advice, and not a product.
