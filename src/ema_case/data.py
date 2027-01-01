"""Read the files the EA writes in the Strategy Tester."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from honest_bt import Bar, Bars

from ema_case.holdout import require_development
from ema_case.periods import Period
from ema_case.servertime import to_utc

BARS_FILE = "EmaRsiAtr_bars.csv"
CONTRACT_FILE = "EmaRsiAtr_contract.csv"
_EMPTY = 1e300  # MT5 marks missing indicator values with DBL_MAX
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True, slots=True)
class Contract:
    """Contract specification as the tester reported it."""

    symbol: str
    size: Decimal  # ounces per lot
    tick: Decimal
    swap_long: Decimal  # points per night
    swap_short: Decimal
    swap_days: tuple[Decimal, ...]  # multiplier for Monday .. Sunday
    raw: dict[str, str]

    def swap(self, lots: Decimal, direction: int, nights: Decimal) -> Decimal:
        """Money added to the account for ``nights`` (already multiplied) rollovers.

        The tester rounds the amount of one night to cents and adds these up.
        """
        points = self.swap_long if direction > 0 else self.swap_short
        return (points * self.tick * self.size * lots).quantize(Decimal("0.01")) * nights


def load_contract(path: Path) -> Contract:
    with path.open(encoding="ascii", newline="") as file:
        raw = {row["key"]: row["value"] for row in csv.DictReader(file)}
    if raw["swap_mode"] != "SYMBOL_SWAP_MODE_POINTS":
        raise ValueError(f"swap mode {raw['swap_mode']} is not implemented")
    digits = Decimal(1).scaleb(-int(raw["digits"]))
    if digits != Decimal(raw["tick_size"]):
        raise ValueError("point and tick size differ; swap and spread are in points")
    return Contract(
        symbol=raw["symbol"],
        size=Decimal(raw["contract_size"]),
        tick=digits,
        swap_long=Decimal(raw["swap_long"]),
        swap_short=Decimal(raw["swap_short"]),
        swap_days=tuple(Decimal(raw[f"swap_{day}"]) for day in _DAYS),
        raw=raw,
    )


@dataclass(frozen=True, slots=True)
class MarketData:
    """All sequences have one entry per bar. Bars are BID prices; ``ts`` is UTC."""

    bars: Bars
    server: tuple[datetime, ...]
    spread: tuple[Decimal, ...]  # the spread field of the H1 bar, in price units
    first_spread: tuple[Decimal | None, ...]  # at the first tick of the bar; None during warm-up
    indicators: tuple[tuple[float | None, ...], ...]  # MT5's ema_fast, ema_slow, rsi, atr
    contract: Contract
    repaired: tuple[tuple[datetime, int], ...] = ()  # bars whose spread field was not positive

    def span(self, period: Period) -> range:
        """Indices of the bars inside ``period``."""
        inside = [i for i, t in enumerate(self.server) if period.start <= t < period.end]
        if not inside:
            raise ValueError(f"no bars in the {period.name} period")
        return range(inside[0], inside[-1] + 1)


def load_market(folder: Path, *, holdout_opened: bool = False) -> MarketData:
    """Load an export. Bars of the holdout are refused unless it was opened."""
    contract = load_contract(folder / CONTRACT_FILE)
    bars: list[Bar] = []
    server: list[datetime] = []
    spread: list[Decimal] = []
    first: list[Decimal | None] = []
    indicators: list[tuple[float | None, ...]] = []
    repaired: list[tuple[datetime, int]] = []
    with (folder / BARS_FILE).open(encoding="ascii", newline="") as file:
        for row in csv.DictReader(file):
            time = datetime.strptime(row["server_time"], "%Y.%m.%d %H:%M")  # noqa: DTZ007
            if not holdout_opened:
                require_development(time + timedelta(hours=1))
            server.append(time)
            opening, high, low, close = (Decimal(row[name]) for name in ("open", "high", "low", "close"))
            bars.append(Bar(to_utc(time), contract.symbol, opening, high, low, close, Decimal(row["tick_volume"])))
            quoted = int(row["spread"])
            if quoted > 0:
                spread.append(quoted * contract.tick)
            elif spread:  # the tester's documented rule: use the last known spread
                spread.append(spread[-1])
                repaired.append((time, quoted))
            else:
                raise ValueError("the first bar has no valid spread")
            points = int(row["first_spread"])
            first.append(points * contract.tick if points >= 0 else None)
            values = (float(row[name]) for name in ("ema_fast", "ema_slow", "rsi", "atr"))
            indicators.append(tuple(None if v > _EMPTY else v for v in values))
    return MarketData(
        Bars(bars), tuple(server), tuple(spread), tuple(first), tuple(indicators), contract, tuple(repaired)
    )
