"""Fill rules and ledger for one bracketed position at a time. All money is Decimal.

honest_bt's engine treats bars as mid prices with one constant spread and takes absolute stop prices.
This case needs bid bars with a spread per bar, exits triggered on the other side of the market, levels
measured from the fill and swap in points, so the fills are made here. Signals, bar types and metrics come from
honest_bt, and a test replays trades in its engine where both models describe the same market.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from math import floor
from typing import Literal

from ema_case.data import MarketData
from ema_case.periods import Period
from ema_case.servertime import to_utc
from ema_case.strategy import Entry

_ZERO = Decimal(0)
DEPOSIT = Decimal(10_000)

ExitReason = Literal["sl", "tp", "end"]


@dataclass(frozen=True, slots=True)
class Costs:
    """Base case: the bar's own spread, no extra slippage, no commission, swap as specified."""

    spread_factor: Decimal = Decimal(1)
    slippage: Decimal = _ZERO  # price units per market or stop fill
    commission_per_lot: Decimal = _ZERO  # per side
    swap: bool = True
    use_first_spread: bool = False  # entries use the spread of the first tick; diagnosis only


@dataclass(frozen=True, slots=True)
class Position:
    """One closed trade. The same type is filled from the MT5 report."""

    side: Literal["buy", "sell"]
    entry_time: datetime  # server time: bar open time in Python, exact time in MT5
    entry_price: Decimal
    exit_time: datetime
    exit_price: Decimal
    reason: ExitReason
    ounces: Decimal
    gross: Decimal
    swap: Decimal
    commission: Decimal
    stop: Decimal | None = None
    target: Decimal | None = None
    ambiguous: bool = False  # stop and target were both inside the exit bar

    @property
    def net(self) -> Decimal:
        return self.gross + self.swap + self.commission

    @property
    def direction(self) -> int:
        return 1 if self.side == "buy" else -1


@dataclass(frozen=True, slots=True)
class EquityMark:
    server: datetime
    close: Decimal  # equity at the close of the bar
    best: Decimal  # bounds of equity inside the bar
    worst: Decimal


@dataclass(frozen=True, slots=True)
class Run:
    positions: tuple[Position, ...]
    equity: tuple[EquityMark, ...]
    deposit: Decimal

    @property
    def net(self) -> Decimal:
        return sum((p.net for p in self.positions), _ZERO)


@dataclass(slots=True)
class _Open:
    way: int
    time: datetime
    price: Decimal
    stop: Decimal
    target: Decimal
    nights: Decimal = _ZERO


def _level(fill: Decimal, offset: float, tick: Decimal) -> Decimal:
    """Price at ``offset`` from the fill, rounded to a tick. Floats, so that halves round as in the EA."""
    return floor((float(fill) + offset) / float(tick) + 0.5) * tick


def _nights(previous: datetime, now: datetime, multipliers: Sequence[Decimal]) -> Decimal:
    """Swap multipliers of all server midnights between two bars."""
    day, total = previous.date(), _ZERO
    while day < now.date():
        total += multipliers[day.weekday()]
        day += timedelta(days=1)
    return total


def simulate(
    data: MarketData,
    signals: Sequence[Entry],
    period: Period | range,
    costs: Costs | None = None,
    deposit: Decimal = DEPOSIT,
) -> Run:
    """Trade ``signals`` (one answer per bar of ``data``) inside ``period``.

    Order of events in a bar: swap for the nights since the last bar; the entry decided at the last
    close, if flat; gaps through a level at the open; then the levels inside the bar, the stop first.
    """
    costs = costs or Costs()
    span = data.span(period) if isinstance(period, Period) else period
    contract = data.contract
    bars, slip = data.bars, costs.slippage
    positions: list[Position] = []
    equity: list[EquityMark] = []
    cash = deposit
    held: _Open | None = None
    pending: Entry | None = None
    ounces = _ZERO

    def commission(oz: Decimal) -> Decimal:
        return -2 * costs.commission_per_lot * oz / contract.size

    def swap(position: _Open) -> Decimal:
        if not costs.swap:
            return _ZERO
        return contract.swap(ounces / contract.size, position.way, position.nights)

    def value(position: _Open, price: Decimal) -> Decimal:
        return cash + position.way * (price - position.price) * ounces + swap(position) + commission(ounces)

    def close(position: _Open, when: datetime, price: Decimal, why: ExitReason, ambiguous: bool) -> None:
        nonlocal cash, held
        positions.append(
            Position(
                side="buy" if position.way > 0 else "sell",
                entry_time=position.time,
                entry_price=position.price,
                exit_time=when,
                exit_price=price,
                reason=why,
                ounces=ounces,
                gross=position.way * (price - position.price) * ounces,
                swap=swap(position),
                commission=commission(ounces),
                stop=position.stop,
                target=position.target,
                ambiguous=ambiguous,
            )
        )
        cash += positions[-1].net
        held = None

    for index in span:
        bar, now = bars[index], data.server[index]
        spread = data.spread[index] * costs.spread_factor
        best = worst = cash
        if held is not None:
            held.nights += _nights(data.server[index - 1], now, contract.swap_days)
        elif pending is not None:
            first = data.first_spread[index]
            at_open = first * costs.spread_factor if costs.use_first_spread and first is not None else spread
            way = 1 if pending > 0 else -1
            fill = bar.open + at_open + slip if way > 0 else bar.open - slip
            ounces = abs(Decimal(pending))
            held = _Open(
                way,
                now,
                fill,
                _level(fill, -way * pending.stop_distance, contract.tick),
                _level(fill, way * pending.target_distance, contract.tick),
            )
        pending = None

        if held is not None:
            way = held.way
            # Prices at which the position can be closed: bid for a long one, ask for a short one.
            shift = _ZERO if way > 0 else spread
            opening, last = bar.open + shift, bar.close + shift
            good, bad = (bar.high, bar.low) if way > 0 else (bar.low + shift, bar.high + shift)
            new = held.time == now
            best = value(held, good if way * (held.target - good) > 0 else held.target)
            worst = value(held, bad if way * (bad - held.stop) > 0 else held.stop)
            if not new and way * (opening - held.stop) <= 0:
                close(held, now, opening - way * slip, "sl", False)
                best = worst = cash
            elif not new and way * (opening - held.target) >= 0:
                close(held, now, opening, "tp", False)
                best = worst = cash
            elif way * (bad - held.stop) <= 0:
                both = way * (good - held.target) >= 0
                close(held, now, held.stop - way * slip, "sl", both)
                worst = min(worst, cash)
            elif way * (good - held.target) >= 0:
                close(held, now, held.target, "tp", False)
                best = max(best, cash)
            elif index == span[-1]:
                close(held, now, last - way * slip, "end", False)
                worst = min(worst, cash)

        mark = cash if held is None else value(held, bar.close if held.way > 0 else bar.close + spread)
        equity.append(EquityMark(now, mark, max(best, mark), min(worst, mark)))
        # A position still open at this close blocks the signal, even if the next open closes it.
        if held is None and signals[index]:
            pending = signals[index]
    return Run(tuple(positions), tuple(equity), deposit)


def drawdown(run: Run) -> Decimal:
    """Largest fall from a running equity peak, as a fraction. Best price first, worst price second."""
    peak, deepest = run.deposit, _ZERO
    for mark in run.equity:
        peak = max(peak, mark.best)
        deepest = max(deepest, (peak - mark.worst) / peak)
    return deepest


def executions(positions: Sequence[Position], symbol: str) -> list[dict[str, str]]:
    """The shared Trades contract: one row per fill, UTC, in time order."""
    rows: list[tuple[datetime, str, Decimal, Decimal, Decimal]] = []
    for p in positions:
        exit_side = "sell" if p.side == "buy" else "buy"
        half = -p.commission / 2
        rows.append((p.entry_time, p.side, p.entry_price, p.ounces, half))
        rows.append((p.exit_time, exit_side, p.exit_price, p.ounces, half))
    return [
        {
            "trade_id": str(number),
            "symbol": symbol,
            "side": side,
            "qty": str(qty),
            "price": str(price),
            "ts": to_utc(time).isoformat(),
            "commission": str(fee),
        }
        for number, (time, side, price, qty, fee) in enumerate(rows, 1)
    ]
