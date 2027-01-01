# Clarifications of SPEC_STRATEGY.md

SPEC_STRATEGY.md is frozen. Where it leaves room for more than one reading, the reading is fixed here. Each section is
dated and committed before any run that it affects. Nothing in this file changes a rule, a parameter or a criterion.

## 2027-01-01, before the first backtest

**Period boundaries**

1. A bar belongs to a period if its open time, in server time, is on or after 00:00 of the first day and before 00:00 of
   the day after the last day. The tester is therefore given `ToDate` = last day + 1.
2. The signal bar has to be inside the period. A cross on the last bar before the period does not open a trade on the
   first bar of the period. A signal on the last bar has no next open and is never filled.

**Orders**

3. Stop and target prices are rounded to the nearest tick.
4. Triggers are inclusive: a long position stops when bid <= stop and takes profit when bid >= target; a short position
   stops when ask >= stop and takes profit when ask <= target. A market that opens beyond a level fills at the open.
5. Stops are attached right after the fill, because they are measured from the fill price. If the broker refuses them
   (stops level), the EA retries on every tick, counts it and the count is reported.

**Python model on H1 bars**

6. MT5 bars are bid prices. Ask = bid + the `spread` field of the same H1 bar. This is the spread the brief asks for;
   the EA also exports the spread of the first tick of each bar, which is used only to measure the error of the bar
   field, never as the main result.
7. If stop and target are both inside one H1 bar, the stop is assumed. MT5 knows the order from ticks. Such trades are
   their own difference category.
8. Swap uses the current contract specification for the whole period. Historical swap rates are not available, and the
   MT5 tester has the same limitation.

**Criteria**

9. A trade is a closed position, including one closed by the end of the period. Its result is profit + swap +
   commission + fee of all its deals.
10. Profit factor is the sum of positive trade results divided by the absolute sum of negative ones. Without losing
    trades it counts as infinite.
11. Maximum equity drawdown is the largest fall from a running equity peak in percent of that peak, open profit
    included. For MT5 it is the report's "Equity Drawdown Relative" (tick by tick). For Python, equity inside each bar is
    marked at the worst price of the bar, limited by the stop, because closes alone would understate it.
12. The criteria are compared with unrounded values where available.

**Reconciliation**

13. Trades match if side and entry bar (H1) are the same, one to one. The match rate is matched trades divided by the
    larger of the two trade counts.
14. The net PnL difference is |Python - MT5| / |MT5|. If MT5's net result is small compared with its gross profit,
    this ratio is unstable; the difference in USD and relative to gross profit is then shown next to it, but the target
    is still judged by the first number.

**Analyses on the development period, fixed in advance**

15. Costs: spread x 0, 1, 1.5, 2, 3 and slippage of 0, 0.10, 0.20, 0.50 USD/oz per market or stop fill; extra commission
    of 0, 3.5, 7 USD per lot and side at the base spread.
16. Heatmaps: fast EMA 10, 15, 20, 25, 30 x slow EMA 40, 50, 60, 80, 100; stop 1.0, 1.5, 2.0, 2.5, 3.0 x target 1.5, 2.0,
    3.0, 4.0, 5.0 ATR. Each with the other parameters at their specified values.
17. Walk-forward: 12 months of training, 3 months of test, rolled by 3 months, over the 25 EMA pairs of item 16, chosen by
    training net profit. The specified parameters over the same test months are the benchmark.
18. Monte Carlo: 10,000 samples with a fixed seed; trades drawn with replacement (spread of net profit, probability of
    profit factor below 1.15) and trades shuffled (spread of drawdown, on closed-trade equity).
