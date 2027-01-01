# Architecture

## Two engines, one source of bars

The EA exports the bars, spreads and indicator values during the same tester run that produces the trades. Python reads
that file. So both engines see the same prices, and the comparison has three layers that can be checked one after another:

1. Indicators: compared bar by bar, no tolerance needed (bit-identical).
2. Signals: follow from the indicators; a missed or extra trade would show up as unmatched.
3. Fills: ticks in MT5, H1 bars in Python. All remaining differences belong here and are categorised.

A separate export would have been simpler to write but could differ from what the strategy saw.

## What comes from honest-backtester and what does not

Used: `Bars` with validation, the event loop that collects the signals (`strategy.signals`), and the look-ahead audit.

Not used: its fills, `CostModel`, `walk_forward` and `run_holdout`. They assume mid prices with one constant spread, stop
prices known before the fill, financing as an annual rate, and a single run per holdout. Here bars are bid, the
spread changes per bar, levels depend on the fill, swap is in points with a triple day, and the holdout is opened by two
engines, one of which is not Python. `execution.py` implements this in about 250 lines. The cost is a second set of fill
rules. `test_same_fills_as_honest_bt_where_both_models_apply` limits the risk: without a spread the two must agree on
entry, exit, reason and profit for random price paths.

## Floats and decimals

Indicators are floats because MT5 uses doubles and the goal is to reproduce them. Stop and target levels are rounded to a tick in floats
for the same reason: an exact decimal calculation would round some halves the other way. From there on, prices and
money are `Decimal`. Monte Carlo uses numpy floats; it is statistics, not accounting.

## Compute and render

`compute` needs the broker's bars and writes small derived files. `render` needs only files in the repository. This makes
"one command regenerates everything" true in a clean clone as far as the licence of the data allows, and the command
says which numbers it did not recompute. Tables are inserted between markers in the Markdown files, so no number
in them is typed by hand. Numbers inside sentences are; they are quoted from those tables.

## The holdout

Three locks, all with the same date:

* the Python runner refuses a tester period that ends after 2026-07-01 00:00 server time;
* the EA stops the test if it sees such a tick without its own flag;
* the loader refuses such bars.

`--open-holdout` lifts them, after writing date, command and commit to `reports/holdout_log.jsonl`. It requires a clean
working tree and works once per engine. Only a run that failed without results may be repeated, with a logged reason.

`ema-case rehearse` builds the complete holdout report from January to June 2026. That way the code for the final step
was finished and looked at before the holdout existed for it.

## Running MT5 from a script

The start file switches off experts on charts, disables cloud agents and closes the terminal after the test. The runner reads the
terminal log and stops its own process if the account is not a demo account. The EA refuses to run outside the
tester. The report is copied byte for byte; the runner searches it for the account number and the local user name first.
