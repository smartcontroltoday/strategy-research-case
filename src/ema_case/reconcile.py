"""Compare the MT5 trade list with the Python one, trade by trade."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from ema_case.execution import Position

_ZERO = Decimal(0)
TARGET_MATCH = Decimal("0.95")
TARGET_PNL = Decimal("0.05")

# One label per trade: the first that applies. The text goes into the report.
CATEGORIES = {
    "only in MT5": "no Python trade with the same side and entry bar",
    "only in Python": "no MT5 trade with the same side and entry bar",
    "exit reason differs": "one engine hit the stop, the other the target or the end of the period",
    "both levels in one bar": "H1 data cannot order stop and target; Python assumes the stop",
    "exit in another bar": "level reached earlier in one engine: wider real ask, or a level shifted by another entry price",
    "delayed entry": "first quote before the trade session opens at 01:05; MT5 enters later than the bar's open",
    "exit at session open": "level passed overnight; MT5 closes when the session opens at 01:05, Python at the bar's open",
    "entry spread": "buy entry: the first tick's spread differs from the spread field of the bar",
    "exit tick": "same entry and level; MT5 fills at the first tick beyond the level, Python at the level",
    "identical": "same entry and exit price",
}


@dataclass(frozen=True, slots=True)
class Pair:
    category: str
    mt5: Position | None
    python: Position | None

    @property
    def difference(self) -> Decimal:
        """Python minus MT5, in account currency."""
        return (self.python.net if self.python else _ZERO) - (self.mt5.net if self.mt5 else _ZERO)


@dataclass(frozen=True, slots=True)
class Reconciliation:
    pairs: tuple[Pair, ...]

    @property
    def matched(self) -> tuple[Pair, ...]:
        return tuple(p for p in self.pairs if p.mt5 and p.python)

    @property
    def count_mt5(self) -> int:
        return sum(p.mt5 is not None for p in self.pairs)

    @property
    def count_python(self) -> int:
        return sum(p.python is not None for p in self.pairs)

    @property
    def match_rate(self) -> Decimal:
        larger = max(self.count_mt5, self.count_python)
        return Decimal(len(self.matched)) / larger if larger else Decimal(1)

    @property
    def net_mt5(self) -> Decimal:
        return sum((p.mt5.net for p in self.pairs if p.mt5), _ZERO)

    @property
    def net_python(self) -> Decimal:
        return sum((p.python.net for p in self.pairs if p.python), _ZERO)

    @property
    def pnl_difference(self) -> Decimal | None:
        """|Python - MT5| / |MT5|."""
        return abs(self.net_python - self.net_mt5) / abs(self.net_mt5) if self.net_mt5 else None

    @property
    def target_met(self) -> bool:
        difference = self.pnl_difference
        return self.match_rate >= TARGET_MATCH and difference is not None and difference <= TARGET_PNL

    def by_category(self) -> list[tuple[str, int, Decimal, Decimal]]:
        """(category, trades, sum of differences, sum of absolute differences), empty ones left out."""
        rows = []
        for name in CATEGORIES:
            group = [p.difference for p in self.pairs if p.category == name]
            if group:
                rows.append((name, len(group), sum(group, _ZERO), sum(map(abs, group), _ZERO)))
        return rows

    def by_source(self) -> dict[str, Decimal]:
        """Where the net difference of matched trades comes from, in account currency."""
        result = {"entry price": _ZERO, "exit price": _ZERO, "swap": _ZERO, "commission": _ZERO}
        for pair in self.matched:
            assert pair.mt5
            assert pair.python
            a, b = pair.mt5, pair.python
            result["entry price"] += a.direction * (a.entry_price - b.entry_price) * b.ounces
            result["exit price"] += a.direction * (b.exit_price - a.exit_price) * b.ounces
            result["swap"] += b.swap - a.swap
            result["commission"] += b.commission - a.commission
        return result


def hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def reconcile(mt5: Sequence[Position], python: Sequence[Position]) -> Reconciliation:
    """Match one to one by side and H1 entry bar."""
    waiting = {(p.side, hour(p.entry_time)): p for p in python}
    if len(waiting) != len(python):
        raise ValueError("two Python trades share side and entry bar")
    pairs = []
    for a in mt5:
        b = waiting.pop((a.side, hour(a.entry_time)), None)
        pairs.append(Pair(_category(a, b) if b else "only in MT5", a, b))
    pairs += [Pair("only in Python", None, b) for b in waiting.values()]
    pairs.sort(key=lambda p: (p.mt5 or p.python).entry_time)  # type: ignore[union-attr]
    return Reconciliation(tuple(pairs))


def _category(a: Position, b: Position) -> str:
    if a.reason != b.reason:
        return "both levels in one bar" if b.ambiguous else "exit reason differs"
    if hour(a.exit_time) != hour(b.exit_time):
        return "exit in another bar"
    same_entry, same_exit = a.entry_price == b.entry_price, a.exit_price == b.exit_price
    if same_entry and same_exit:
        return "identical"
    # The first tick of a bar arrives within seconds; a minute later the order was waiting.
    if not same_entry and a.entry_time - hour(a.entry_time) >= timedelta(minutes=1):
        return "delayed entry"
    opening = a.exit_time.replace(hour=1, minute=5, second=0)
    if not same_exit and opening <= a.exit_time < opening + timedelta(minutes=2):
        return "exit at session open"
    return "exit tick" if same_entry else "entry spread"
