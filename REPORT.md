# EMA cross with RSI filter and ATR exits on hourly gold: a case study

**Question.** Does a textbook trend entry on XAUUSD H1 survive real costs and unseen data, judged by criteria written
before the first backtest? And do two independent engines, MetaTrader 5 and a Python port, agree about it?

**Short answer.** No, and yes. The strategy fails its criteria on unseen data: the small profit is not worth the
drawdown taken for it. The engines agree on every trade and on the verdict.

<!-- BEGIN verdict -->
| Criterion | MT5 | Python |
|---|---:|---:|
| Profit factor >= 1.15 | 1.0587 (FAIL) | 1.0580 (FAIL) |
| Maximum equity drawdown <= 20 % | 29.05 % (FAIL) | 29.51 % (FAIL) |
| At least 30 trades | 59 (pass) | 59 (pass) |

**Verdict: FAIL.**
<!-- END verdict -->

The strategy was written for this study. It is not sold, not recommended, and nothing here is financial advice.

## 1. Method

The rules, parameters, periods and criteria are in [SPEC_STRATEGY.md](SPEC_STRATEGY.md), committed before any backtest.
A long signal is EMA(20) crossing above EMA(50) on a closed H1 bar with RSI(14) above 50; a short signal is the mirror
image. The entry is a market order at the next open, with a stop of 1.5 ATR and a target of 3 ATR from the fill price.
One position of 10 oz at a time on a deposit of 10,000 USD.

| Period | Dates (server time, inclusive) | Use |
|---|---|---|
| Development | 2024-01-01 to 2026-06-30 | reconciliation, sensitivity, walk-forward, Monte Carlo |
| Holdout | 2026-07-01 to 2026-12-31 | opened once per engine, after everything else was finished |

Points the specification leaves open were decided in writing and committed before the runs they affect:
[docs/SPEC_CLARIFICATIONS.md](docs/SPEC_CLARIFICATIONS.md).

**MetaTrader 5.** The EA [mql5/EmaRsiAtr.mq5](mql5/EmaRsiAtr.mq5) ran in the Strategy Tester from the command line, on
a demo account, with every tick based on real ticks and no execution delay.

<!-- BEGIN tester -->
| Item | Value |
|---|---|
| Symbol, timeframe, dates given to the tester | XAUUSD, H1 (2024.01.01 - 2026.07.01) |
| First and last bar (server time) | 2024-01-02 01:00:00 / 2026-06-30 23:00:00 |
| H1 bars in the period / warm-up bars | 14736 / 5875 |
| Modelling | every tick based on real ticks |
| History quality (as printed) | 99% real ticks |
| Ticks | 156,008,513 |
| Terminal build | 6230 |
| Delayed / lost entries, refused stop levels | 8 / 0, 0 |
| Bars with an impossible spread, replaced in Python | 2 |
<!-- END tester -->

Real ticks cover the whole development period, 2024 included, with two exceptions that the tester reports: on
2024-03-27 most real ticks were discarded and on 2025-11-11 about three hours are missing. Ticks were generated there.

<!-- BEGIN contract -->
| Item | Value |
|---|---|
| Contract size | 100 oz per lot |
| Tick size / tick value per lot | 0.01 / 1 USD |
| Minimum stop distance | 100 points |
| Swap mode | points per night |
| Swap long / short | -50.60 / 10.29 points |
| Triple swap | Wednesday |
| Commission | none charged in any deal |
| Leverage | 1:100 |
| Execution | Instant |
| Trade session | Mon-Fri 01:05-23:59 (quotes from 01:00) |
<!-- END contract -->

**Python.** The same EA run exported every H1 bar with its spread and the indicator values MT5 used. The Python port
recomputes the indicators, takes signals inside the event loop of
[honest-backtester](vendor/README.md), which never shows a strategy an unclosed bar, and fills orders on those bars.
Bars are bid prices; the ask is bid + the bar's spread. Longs buy at ask and close on bid, shorts sell at bid and close
on ask. If a bar contains both stop and target, the stop is assumed.

**Deviation from the brief.** The brief asked for a price export with the `MetaTrader5` Python package. That package
needs Windows; this work was done on macOS with MT5 under Wine. The export runs inside the Strategy Tester instead. An
advantage: bars and indicator values come from the very run that produced the trades.

## 2. Do the engines agree?

Indicators first. Every value of every exported bar, warm-up included:

<!-- BEGIN indicators -->
| Indicator | Values compared | Bit-identical | Largest difference | Defined in one engine only |
|---|---:|---:|---:|---:|
| ema_fast | 20611 | 20611 | 0.0e+00 | 0 |
| ema_slow | 20611 | 20611 | 0.0e+00 | 0 |
| rsi | 20597 | 20597 | 0.0e+00 | 0 |
| atr | 20598 | 20598 | 0.0e+00 | 0 |
<!-- END indicators -->

Then trades, matched one to one by side and entry bar:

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

Every trade belongs to exactly one category:

<!-- BEGIN categories -->
| Category | Cause | Trades | Net difference, USD | Sum of absolute differences, USD |
|---|---|---:|---:|---:|
| exit in another bar | level reached earlier in one engine: wider real ask, or another entry price | 4 | 1.53 | 1.53 |
| delayed entry | quotes start before the trade session (01:05), so MT5 enters after the bar's open | 7 | 1.70 | 1.70 |
| exit at session open | level passed overnight; MT5 closes when trading starts at 01:05, Python at the open | 8 | -37.30 | 55.90 |
| entry spread | buy entry: the first tick's spread differs from the spread field of the bar | 98 | 94.40 | 193.20 |
| exit tick | same entry and level; MT5 fills at the first tick beyond the level, Python at the level | 109 | -105.50 | 423.50 |
| identical | same entry and exit price | 16 | 0.00 | 0.00 |
<!-- END categories -->

Differences partly cancel, which is why the last column matters. Split by source:

<!-- BEGIN sources -->
| Source | Python minus MT5, USD |
|---|---:|
| entry price | 144.80 |
| exit price | -191.00 |
| swap | 1.03 |
| commission | 0.00 |
<!-- END sources -->

The five largest differences:

<!-- BEGIN largest -->
| Entry (server time) | Side | Category | MT5 entry / exit | Python entry / exit | Difference, USD |
|---|---|---|---:|---:|---:|
| 2025-10-21 17:00 | sell | exit tick | 4173.75 / 4065.02 | 4173.75 / 4080.18 | -151.60 |
| 2026-02-03 23:00 | buy | entry spread | 4944.91 / 4861.93 | 4944.06 / 4867.39 | 63.10 |
| 2024-10-03 13:00 | sell | exit tick | 2644.88 / 2655.16 | 2644.88 / 2652.09 | 30.70 |
| 2026-01-02 13:00 | buy | exit tick | 4396.45 / 4373.18 | 4396.45 / 4375.23 | 20.50 |
| 2024-01-26 19:00 | sell | exit at session open | 2018.17 / 2024.11 | 2018.17 / 2026.03 | -19.20 |
<!-- END largest -->

The largest one is a target hit in an hour in which gold fell by 90 USD: MT5 filled at the first tick beyond the level,
15 USD better than the level, while Python fills at the level.

![Difference per trade](reports/charts/reconciliation.png)

Two real defects were found on the way, and both were fixed for a documented reason and not because of the result:

* **MT5.** The broker quotes gold from 01:00 but accepts orders from 01:05. Eight entries at the first tick of a day were
  rejected, and the first version of the EA gave up. It now repeats the order during the bar. Before the fix: 236 trades
  and 4,203.38 USD; after it: 242 trades and 3,369.81 USD. The fix made the result worse.
* **Data.** Two H1 bars of 2025-08-11 carry a spread of about -335,000 points. Python at first "bought back" gold at
  12.45 USD and reported 36,515.79 USD. Non-positive spreads are now replaced by the last valid one, which is the
  documented behaviour of the tester. Without a second engine to compare with, this could have passed as a good year.

## 3. Development period

<!-- BEGIN development-results -->
|  | MT5 | Python |
|---|---:|---:|
| Trades | 242 | 242 |
| Net profit, USD | 3,369.81 | 3,324.64 |
| Profit factor (net of costs) | 1.1162 | 1.1157 |
| Maximum equity drawdown | 30.74 % | 30.89 % |
| Winning trades | 32.6 % | 32.6 % |
| Swap, USD | -340.49 | -339.46 |
| Commission, USD | 0.00 | 0.00 |
<!-- END development-results -->

![Equity and drawdown, development](reports/charts/development_equity.png)

The development period itself would not meet the criteria: the profit factor is below 1.15 and the drawdown above 20 %.
The profit is not spread over time either:

<!-- BEGIN by-year -->
|  | MT5 trades | MT5 net, USD | MT5 PF | Python trades | Python net, USD | Python PF |
|---|---:|---:|---:|---:|---:|---:|
| 2024 | 100 | -492.78 | 0.9252 | 100 | -484.65 | 0.9257 |
| 2025 | 91 | 249.44 | 1.0243 | 91 | 91.04 | 1.0089 |
| 2026 | 51 | 3,613.15 | 1.2974 | 51 | 3,718.25 | 1.3098 |
| Long | 121 | 884.60 | 1.0637 | 121 | 1,006.90 | 1.0735 |
| Short | 121 | 2,485.21 | 1.1643 | 121 | 2,317.74 | 1.1542 |
<!-- END by-year -->

2024 lost money and 2025 was flat. The first quarter of 2026 alone earned 5,251 USD in MT5, more than the whole period; the
second quarter lost 1,638 USD. The median ATR of an H1 bar rose from 4.0 USD in the first quarter of 2024 to 26.6 USD in
the first quarter of 2026. With a fixed size, wins and losses grow with it, so a few weeks dominate the sum.

**Costs.** Net profit in USD, profit factor in brackets:

<!-- BEGIN costs -->
| Spread | slippage 0 | slippage 0.10 | slippage 0.20 | slippage 0.50 |
|---|---:|---:|---:|---:|
| 0 x | 3,331.11 (1.12) | 3,165.01 (1.11) | 2,952.32 (1.10) | 2,115.64 (1.07) |
| 1 x | 3,324.64 (1.12) | 3,255.59 (1.11) | 2,618.94 (1.09) | 2,274.76 (1.08) |
| 1.5 x | 3,460.93 (1.12) | 2,773.12 (1.10) | 2,615.04 (1.09) | 2,270.51 (1.08) |
| 2 x | 2,940.57 (1.10) | 2,769.77 (1.10) | 2,611.84 (1.09) | 2,126.96 (1.07) |
| 3 x | 2,932.87 (1.10) | 2,774.84 (1.10) | 2,605.04 (1.09) | 1,148.16 (1.04) |
<!-- END costs -->

![Cost sensitivity](reports/charts/costs.png)

The spread has little effect because stop and target are measured from the fill: a wider spread does not change the size
of a win or a loss, only how often each is reached. The small gain at 1.5 x spread is noise of that kind: a few trades
ended differently. Slippage on stops is a direct loss and matters more.

<!-- BEGIN other-costs -->
| Variant | Net, USD | Profit factor | Drawdown | Trades |
|---|---:|---:|---:|---:|
| Commission 0 USD per lot and side | 3,324.64 | 1.1157 | 30.89 % | 242 |
| Commission 3.5 USD per lot and side | 3,155.24 | 1.1094 | 31.27 % | 242 |
| Commission 7 USD per lot and side | 2,985.84 | 1.1031 | 31.65 % | 242 |
| No swap | 3,664.10 | 1.1283 | 30.18 % | 242 |
| Entry spread from the first tick | 3,323.54 | 1.1157 | 30.89 % | 242 |
<!-- END other-costs -->

**Parameters: plateau or spike?** These maps describe; they were not used to choose anything.

![Heatmaps](reports/charts/heatmaps.png)

Neighbouring EMA pairs range from a loss of 4,362 USD to a profit of 8,045 USD. Results are better around 20-30 / 50-60,
but one step away, at 15 / 60, there is a loss. The best cell of the exit map (1.0 / 4.0) earns 8,813 USD and its
three direct neighbours between 3,847 and 5,213 USD. That is closer to scattered good cells than to a broad plateau. The specified values are neither the best nor the worst. With 49 variants on one price history, some good
cells are expected by chance.

**Walk-forward.** In each step the EMA pair with the best net profit of the last 12 months trades the next quarter.

<!-- BEGIN walk-forward -->
| Test quarter from | Chosen EMA pair | Training net | Test net, chosen | Test net, 20/50 |
|---|---|---:|---:|---:|
| 2025-01-01 | 30/100 | 667.47 | -899.11 | -689.84 |
| 2025-04-01 | 20/60 | 501.70 | 2,533.99 | 898.02 |
| 2025-07-01 | 20/60 | 3,103.53 | 408.61 | 16.74 |
| 2025-10-01 | 25/50 | 2,835.37 | 618.27 | -133.88 |
| 2026-01-01 | 20/60 | 4,412.97 | 2,810.52 | 5,338.71 |
| 2026-04-01 | 25/40 | 8,983.86 | -2,068.81 | -1,620.46 |
| **Total** |  |  | **3,403.47** | **3,809.29** |
<!-- END walk-forward -->

![Walk-forward](reports/charts/walk_forward.png)

Choosing parameters did not beat the fixed pair. The chosen pair changed in four of five steps, and both
lines owe most of their profit to the second quarter of 2025 and the first of 2026.

**Monte Carlo.** 10,000 samples of the 242 MT5 trades:

<!-- BEGIN monte-carlo -->
| Quantity | 5 % | 50 % | 95 % | Probability |
|---|---:|---:|---:|---:|
| Net profit, USD (drawn with replacement) | -6,103.44 | 3,091.02 | 13,497.93 | loss: 29.5 % |
| Profit factor (drawn with replacement) | 0.80 | 1.11 | 1.50 | below 1.15: 58.1 % |
| Drawdown on closed trades (reordered) | 23.1 % | 34.2 % | 56.6 % | above 20 %: 99.2 % |
<!-- END monte-carlo -->

![Monte Carlo](reports/charts/monte_carlo.png)

A loss is well inside the range of outcomes that the same trades could have produced. Drawn trades are treated as independent,
which ignores that large trades came in clusters.

## 4. Holdout

<!-- BEGIN holdout-results -->
|  | MT5 | Python |
|---|---:|---:|
| Trades | 59 | 59 |
| Net profit, USD | 568.80 | 559.20 |
| Profit factor (net of costs) | 1.0587 | 1.0580 |
| Maximum equity drawdown | 29.05 % | 29.51 % |
| Winning trades | 35.6 % | 35.6 % |
| Swap, USD | -70.30 | -70.30 |
| Commission, USD | 0.00 | 0.00 |
<!-- END holdout-results -->

<!-- BEGIN holdout-tester -->
| Item | Value |
|---|---|
| Symbol, timeframe, dates given to the tester | XAUUSD, H1 (2026.07.01 - 2027.01.01) |
| First and last bar (server time) | 2026-07-01 01:00:00 / 2026-12-31 23:00:00 |
| H1 bars in the period / warm-up bars | 2998 / 8821 |
| Modelling | every tick based on real ticks |
| History quality (as printed) | 100% real ticks |
| Ticks | 48,709,612 |
| Terminal build | 6230 |
| Delayed / lost entries, refused stop levels | 0 / 0, 0 |
| Bars with an impossible spread, replaced in Python | 0 |
<!-- END holdout-tester -->

Reconciliation on the holdout:

<!-- BEGIN holdout-match -->
| Check | Result | Target |
|---|---:|---:|
| Trades in MT5 / Python | 59 / 59 |  |
| Matched by side and entry bar | 59 (100.00 %) | >= 95 % |
| Net profit MT5 / Python, USD | 568.80 / 559.20 |  |
| Net profit difference | -9.60 USD (1.69 %) | <= 5 % |
| Difference relative to MT5 gross profit | 0.09 % |  |
| Target met | yes |  |
<!-- END holdout-match -->

<!-- BEGIN holdout-categories -->
| Category | Cause | Trades | Net difference, USD | Sum of absolute differences, USD |
|---|---|---:|---:|---:|
| delayed entry | quotes start before the trade session (01:05), so MT5 enters after the bar's open | 2 | 7.30 | 7.30 |
| entry spread | buy entry: the first tick's spread differs from the spread field of the bar | 25 | 3.70 | 28.10 |
| exit tick | same entry and level; MT5 fills at the first tick beyond the level, Python at the level | 30 | -20.60 | 83.00 |
| identical | same entry and exit price | 2 | 0.00 | 0.00 |
<!-- END holdout-categories -->

![Equity and drawdown, holdout](reports/charts/holdout_equity.png)

Two of three criteria are missed in both engines, so the verdict does not depend on which engine is believed. The period
ended 569 USD up in MT5, but equity had fallen by 29 % by the middle of October, and the gain comes from November and
December. A profit of 569 USD on 59 trades says little: two more stops like the two largest
ones (398.70 and 381.20 USD) would have erased it.

The two "delayed entry" trades are days on which the first quote itself came at 01:05. The EA did not have to repeat an
order; Python books the entry on the 01:00 bar in any case.

Log of every opening, written by the program before each run:

<!-- BEGIN holdout-log -->
| UTC | Engine | Event | Command or detail | Commit |
|---|---|---|---|---|
| 2027-01-01T00:53:13+00:00 | mt5 | opened | `ema-case mt5-run holdout --open-holdout` | 9c023faf68 |
| 2027-01-01T00:53:48+00:00 | mt5 | finished | `report and export written` |  |
| 2027-01-01T00:53:48+00:00 | python | opened | `ema-case python-run holdout --open-holdout` | 9c023faf68 |
| 2027-01-01T00:53:49+00:00 | python | finished | `results written` |  |
<!-- END holdout-log -->

## 5. Conclusion

**FAIL**, by the criteria of SPEC_STRATEGY.md.

* The hypothesis was that an EMA cross confirmed by momentum starts moves large enough to pay for costs. The profit
  factor after costs was 1.12 in development and 1.06 in the holdout. Neither is distinguishable from no edge: 29.5 % of
  the resampled development histories end with a loss.
* The size is too large for the deposit. Drawdowns near 30 % in both periods come from 10 oz on 10,000 USD while the median
  hourly ATR was 16.4 USD in the holdout against 4.0 to 6.6 USD in the quarters of 2024. A smaller size would lower the drawdown but not raise the profit factor, and
  trying it now would be fitting to data already seen.
* The holdout is used up. A changed version of this strategy would need new data.
* What did work is the comparison of two engines. It found a broker rule (no orders before 01:05) and corrupt spreads
  that would have multiplied the Python result by ten.

## 6. Limitations

* One instrument, one broker, one demo account's price history. Live fills would be worse than the tester's, which fills
  the full size at once and without delay.
* Swap rates are the broker's current ones for the whole period; old rates are not available in the tester or the export.
* Python knows one spread per hour, and the field of an H1 bar never exceeds the spread of the
  hour's first tick. At some openings that first spread is above 5 USD. The comparison with MT5 shows how much this costs: little here.
* Python's drawdown assumes the best price of a bar came before the worst, an upper bound. MT5's is measured on ticks.
* The holdout dates were fixed in advance, but gold's rise of 2025-2026 was public knowledge when the strategy was
  written. The holdout protects against fitting parameters, not against that.
* The broker's raw bars cannot be redistributed. Trade lists, the MT5 report and derived results are in `reports/`; the raw
  step needs an MT5 installation with the same broker ([docs/DATA.md](docs/DATA.md)).
