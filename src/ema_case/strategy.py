"""The signal rules of SPEC_STRATEGY.md. Nothing here knows about positions, costs or the future."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Self

from honest_bt import BacktestConfig, Bar, Bars, run_backtest

from ema_case.indicators import Atr, Ema, Rsi


@dataclass(frozen=True, slots=True)
class Params:
    """Defaults are the specified values. Other values occur only in the sensitivity analyses."""

    fast: int = 20
    slow: int = 50
    rsi: int = 14
    rsi_level: float = 50.0
    atr: int = 14
    stop_atr: float = 1.5
    target_atr: float = 3.0
    lots: Decimal = Decimal("0.10")

    def __post_init__(self) -> None:
        if not 0 < self.fast < self.slow:
            raise ValueError("need 0 < fast < slow")
        if self.stop_atr <= 0 or self.target_atr <= 0 or self.lots <= 0:
            raise ValueError("distances and lots must be positive")


class Entry(Decimal):
    """Signed size in ounces to enter at the next open if flat, 0 for "nothing to do".

    A ``Decimal`` like every answer of the shared strategy contract. honest_bt's ``Target`` cannot be
    used: its stop and target are absolute prices, and this strategy measures them from a fill price
    that is unknown when the signal is given.
    """

    stop_distance: float
    target_distance: float

    def __new__(cls, size: Decimal | int, stop_distance: float = 0.0, target_distance: float = 0.0) -> Self:
        self = super().__new__(cls, size)
        self.stop_distance = stop_distance
        self.target_distance = target_distance
        return self


NOTHING = Entry(0)


class EmaRsiAtr:
    """``on_bar`` is the shared contract; ``update`` is the same rule fed one closed bar at a time."""

    def __init__(self, params: Params | None = None, contract_size: Decimal = Decimal(100)) -> None:
        self.params = params or Params()
        self._size = self.params.lots * contract_size
        self._reset()

    def _reset(self) -> None:
        p = self.params
        self.fast, self.slow = Ema(p.fast), Ema(p.slow)
        self.rsi, self.atr = Rsi(p.rsi), Atr(p.atr)
        self._seen = 0

    def on_bar(self, history: Bars, /) -> Decimal:
        if len(history) < self._seen:
            self._reset()
        answer = NOTHING
        for index in range(self._seen, len(history)):
            answer = self.update(history[index])
        return answer

    def update(self, bar: Bar) -> Entry:
        self._seen += 1
        fast_before, slow_before = self.fast.value, self.slow.value
        close = float(bar.close)
        fast, slow = self.fast.update(close), self.slow.update(close)
        rsi = self.rsi.update(close)
        atr = self.atr.update(float(bar.high), float(bar.low), close)
        if fast_before is None or slow_before is None or rsi is None or atr is None or atr <= 0:
            return NOTHING
        p = self.params
        if fast_before <= slow_before and fast > slow and rsi > p.rsi_level:
            return Entry(self._size, p.stop_atr * atr, p.target_atr * atr)
        if fast_before >= slow_before and fast < slow and rsi < p.rsi_level:
            return Entry(-self._size, p.stop_atr * atr, p.target_atr * atr)
        return NOTHING


def quick_signals(bars: Bars, params: Params, contract_size: Decimal) -> list[Entry]:
    """One answer per bar. Cannot look ahead either: ``update`` is given one bar at a time."""
    strategy = EmaRsiAtr(params, contract_size)
    return [strategy.update(bar) for bar in bars]


class _Recorder:
    def __init__(self, strategy: EmaRsiAtr) -> None:
        self.strategy = strategy
        self.answers: list[Entry] = []

    def on_bar(self, history: Bars, /) -> Decimal:
        answer = self.strategy.on_bar(history)
        assert isinstance(answer, Entry)
        self.answers.append(answer)
        return Decimal(0)


def signals(bars: Bars, params: Params, contract_size: Decimal) -> list[Entry]:
    """One answer per bar, collected inside honest_bt's event loop.

    That loop hands out closed bars only and is tested against look-ahead in its own project. It is
    told to stay flat; orders are executed by ``execution.py``.
    """
    recorder = _Recorder(EmaRsiAtr(params, contract_size))
    run_backtest(bars, recorder, BacktestConfig())
    return recorder.answers
