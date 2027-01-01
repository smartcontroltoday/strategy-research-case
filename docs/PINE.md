# pine/EmaRsiAtr.pine compared with the specification

The Pine version is used by the owner on TradingView and was left unchanged. Signals, distances, size, one position at
a time and the simple-average ATR match SPEC_STRATEGY.md. These points do not, found by reading the code; the script was
not run here:

| Point | Specification, MT5, Python | Pine version |
|---|---|---|
| Period boundaries | 00:00 broker server time | 00:00 UTC. The default end, 2026-07-01 00:00 UTC, is 03:00 server time, so the last two H1 bars of its development run (01:00 and 02:00 on 2026-07-01) already lie in the holdout |
| Bid and ask | long buys at ask; short exits trigger on ask | one price for everything; no spread is modelled, and slippage is 0 |
| Swap | charged per night | not modelled |
| Price data | the broker's | the feed chosen on the chart; bars, and so signals, can differ |
| Order of stop and target inside a bar | ticks (MT5) or stop first (Python) | TradingView's own assumption about the path inside a bar, unless Bar Magnifier is used |
| Entry while the trade session is closed | 01:05 at the earliest | the bar's open |

Results of the Pine version should therefore be similar, not equal, and it must not be used to judge the holdout.
