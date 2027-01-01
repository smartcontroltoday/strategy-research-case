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

## 2027-01-01, after the first development run, before the second

19. The first development run (EA at commit "Add the EA, the tester runner and the holdout lock") rejected 8 of its entry
    orders with "market closed" (retcode 10018). All 8 were at the first tick of the trading day: the broker's trade
    session opens a few minutes after its first quote. The EA gave up after one attempt, so a valid signal produced no
    trade. The specification asks for an entry at the open of bar t+1. Reading: the entry is made at the first moment
    of bar t+1 at which the broker accepts an order; if there is none in that bar, the signal is lost. The EA now
    repeats the order on following ticks of the same bar. The stop distance still uses ATR[t].

    This was decided after seeing a development result, which is why that result is kept here: 236 trades, net profit
    4,203.38 USD, profit factor 1.15, relative equity drawdown 29.29 %. The reason for the change is the rejected
    orders, not the result; the effect on the result was not known when this was written.
20. Python enters at the bar's open price in these cases, because H1 bars do not show when the session opens. The
    price difference is reported as a reconciliation category.

## 2027-01-01, before the first Python run

21. Item 11 for Python, in full: inside a bar the best price (limited by the target) is assumed to come before the worst
    price (limited by the stop). The running peak is updated with the first and the fall measured at the second. H1
    bars do not show the real order, so this is an upper bound of the drawdown, in line with item 7.
22. Swap is charged for every midnight of server time the position is held over, with the multiplier of the day that
    ends (Wednesday 3, other working days 1, weekend 0), as the contract specification of the tester states.
23. Server time is New York time + 7 hours (UTC+2 in US winter time, UTC+3 in US summer time). Evidence and the command
    that reproduces it are in docs/DATA.md.
24. Python uses spread from the bar, no extra slippage and no commission in the base case, because the tester was run
    without delay and the broker charges no commission on this symbol. Item 15 varies them.

## 2027-01-01, after the first Python run on development data

25. The export contains H1 bars with an impossible `spread` field: -334,610 and -335,116 points on 2025-08-11 at 17:00
    and 18:00 server time, and two zeros in the 2023 warm-up. Taken literally, they let a short position "buy back" gold
    at 12.45 USD and turned a net result of about 3,000 USD into 36,515.79 USD. A spread of zero or less is replaced by
    the last valid one. This is what the MT5 tester does ("If the spread is less than or equal to zero in the historical
    data, then the last known spread is used", mql5.com/en/docs/runtime/testing). Every replacement is counted and listed
    in the results. The rule applies to every period, the holdout included.
