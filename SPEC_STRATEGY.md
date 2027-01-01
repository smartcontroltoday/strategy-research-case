# Strategy specification: EMA cross with RSI filter and ATR exits

Written and committed before any backtest of this strategy. The rules, parameters and pass criteria below do not
change after results are seen. The strategy was written only for this case study; it is not sold or recommended.

## Hypothesis

On hourly gold, a crossover of two moving averages that agrees with the sign of momentum starts moves that are large
enough, relative to recent volatility, to pay for costs with a 1:2 stop-to-target ratio. This is a common textbook
idea, so the prior expectation is that it has little or no edge after costs.

## Market and data

| Item | Value |
|---|---|
| Instrument | XAUUSD, H1 |
| Full period | 2024-01-01 to 2026-12-31 |
| Development | 2024-01-01 to 2026-06-30 |
| Holdout | 2026-07-01 to 2026-12-31, run once |

Dates are inclusive. The broker's exact symbol name, server time offset and the real last bar are recorded in
REPORT.md. Period boundaries are in broker server time for the MT5 and Python runs, so both use the same bars.

## Rules

Everything is computed on closed bars.

- EMA(20) and EMA(50) of close, seeded with the first close.
- RSI(14) of close with Wilder smoothing, seeded with the simple average of the first 14 changes.
- ATR(14) as MetaTrader 5 `iATR` computes it: a **simple** moving average of true range. Many platforms, TradingView's
  `ta.atr` included, use Wilder smoothing instead, which gives different stops.
- Long signal on bar t: `EMA20[t-1] <= EMA50[t-1]`, `EMA20[t] > EMA50[t]`, `RSI[t] > 50`.
- Short signal on bar t: `EMA20[t-1] >= EMA50[t-1]`, `EMA20[t] < EMA50[t]`, `RSI[t] < 50`.
- Entry: market order at the open of bar t+1. Longs buy at ask, shorts sell at bid.
- Stop loss 1.5 x ATR[t] and take profit 3.0 x ATR[t], both measured from the fill price.
- Long exits trigger on bid, short exits on ask.
- One position at a time. A signal is ignored if a position is open at the close of bar t, even if that position then
  closes at the open of bar t+1.
- Size 0.10 lot (10 oz). Deposit 10,000 USD. Leverage 1:100. No martingale, grid or averaging.
- A position still open at the end of a period is closed at the last available price and counted.

## Criteria

Applied to the holdout, after spread, commission, slippage and swap. PASS needs all three:

1. Profit factor >= 1.15 (gross profit / gross loss, trades net of costs)
2. Maximum equity drawdown <= 20 %
3. At least 30 trades

Anything else is FAIL. The holdout is run once in MT5 and once in Python. If the two disagree on a criterion, the
verdict is FAIL and the disagreement is reported.

Sensitivity analysis, the parameter heatmap, walk-forward and Monte Carlo use the development period only. They are for
reporting and are never used to choose a better parameter set.
