# Data

## What is and is not in the repository

| Item | In the repository | Reason |
|---|---|---|
| Broker's H1 bars, spreads and indicator values (`data/broker/`) | no | no permission to redistribute |
| Tester report and its charts (`reports/mt5/`) | yes | our own test result |
| Trade lists, daily equity, analysis results (`reports/results/`) | yes | derived |
| Synthetic sample in the same file format (`data/sample/`) | yes | made by `python -m ema_case.synthetic` |

## Getting the broker data

Broker: Forex Club, server "ForexClub-MT5 Demo Server", symbol `XAUUSD`. On macOS with MT5 under Wine:

```bash
export MT5_WINEPREFIX="..."   # Wine prefix that contains drive_c/Program Files/MetaTrader 5
export MT5_WINE="..."         # its wine binary
uv run ema-case mt5-compile
uv run ema-case mt5-run development    # report, bars and journal go to data/broker/development
uv run ema-case mt5-clean              # removes the EA from the installation
uv run ema-case all
```

The terminal must have a saved demo login; the program never handles the password. It refuses to start if any terminal
is already running, and stops if the log does not say "demo account". The start file follows the
[official key list](https://www.metatrader5.com/en/terminal/help/start_advanced/start). `[Experts] Enabled=0` keeps
experts on charts off and does not prevent tester runs.

On Windows the same `.ini` text (`config_text` in `src/ema_case/mt5_runner.py`) works with `terminal64.exe /config:...`,
but that was not tried.

Running the development test twice gave byte-identical reports and exports.

## Server time

Bars carry broker server time. It is New York time + 7 hours: UTC+2 in US winter time and UTC+3 in US summer time.

Evidence. Shanghai has no summer time, and its gold market opens at 01:00 UTC. The server hour of the Asian volume peak
therefore gives the offset. The weeks in which the US has changed its clocks and Europe has not decide between the two
calendars:

<!-- BEGIN server-time -->
| Season | Days | Server hour of the Asian peak | Implied offset |
|---|---:|---:|---:|
| US summer, EU summer | 519 | 04:00 | UTC+3 |
| US summer, EU winter | 69 | 04:00 | UTC+3 |
| US winter, EU winter | 313 | 03:00 | UTC+2 |
<!-- END server-time -->

In those weeks the offset is already 3 hours, so the server follows the US calendar. In addition, the daily trading break
falls on 00:00 to 01:00 server time all year, which is 17:00 to 18:00 in New York.

Period boundaries are in server time in both engines. Python converts bar times to UTC for honest-backtester and for the
published execution lists.

## Notes of the tester on its ticks

<!-- BEGIN data-notes -->
```text
XAUUSD,H1: history begins from 2023.01.03 01:00
XAUUSD,H1 (ForexClub-MT5 Demo Server): generating based on real ticks
XAUUSD : 2024.03.27 23:59 - real ticks absent for 1 minutes out of 1364 total minute bars within a day
XAUUSD : 2024.03.27 23:59 - real ticks discarded for 1309 minutes out of 1364 total minute bars within a day
XAUUSD : 2025.11.11 23:59 - real ticks absent for 189 minutes out of 1375 total minute bars within a day
XAUUSD : real ticks begin from 2024.01.02 00:00:00
XAUUSD : 2024.01.01 00:00 - 2026.07.01 00:00  real ticks absent for 190 minutes of 881282 total minute bars, every tick generation used
XAUUSD : 2024.01.01 00:00 - 2026.07.01 00:00  real ticks discarded for 1309 minutes of 881282 total minute bars, every tick generation used
```
<!-- END data-notes -->

## Checks on load

`load_market` refuses bars of the holdout unless it was opened, converts times to UTC, lets honest-backtester validate the bars (order,
duplicates, high/low), and replaces spreads of zero or less by the last valid one. Replacements are listed in
`reports/results/<period>/summary.json`.
