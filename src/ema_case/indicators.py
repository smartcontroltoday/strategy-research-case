"""EMA, RSI and ATR exactly as MetaTrader 5 computes them, one closed bar at a time.

Binary floats on purpose: MT5 uses doubles, and the goal is to reproduce its values. Prices of
orders and all money are Decimal and are computed elsewhere.
"""

from __future__ import annotations

from collections import deque


class Ema:
    """Seeded with the first price."""

    def __init__(self, period: int) -> None:
        if period < 1:
            raise ValueError("period must be >= 1")
        self._alpha = 2.0 / (1.0 + period)
        self.value: float | None = None

    def update(self, price: float) -> float:
        if self.value is None:
            self.value = price
        else:
            self.value = price * self._alpha + self.value * (1.0 - self._alpha)
        return self.value


class Rsi:
    """Wilder smoothing, seeded with the simple average of the first ``period`` changes."""

    def __init__(self, period: int) -> None:
        if period < 1:
            raise ValueError("period must be >= 1")
        self._period = period
        self._previous: float | None = None
        self._changes = 0
        self._gain = 0.0
        self._loss = 0.0
        self.value: float | None = None

    def update(self, price: float) -> float | None:
        if self._previous is None:
            self._previous = price
            return None
        change = price - self._previous
        self._previous = price
        gain, loss = max(change, 0.0), max(-change, 0.0)
        n = self._period
        self._changes += 1
        if self._changes <= n:
            self._gain += gain
            self._loss += loss
            if self._changes < n:
                return None
            self._gain /= n
            self._loss /= n
        else:
            self._gain = (self._gain * (n - 1) + gain) / n
            self._loss = (self._loss * (n - 1) + loss) / n
        if self._loss != 0.0:
            self.value = 100.0 - 100.0 / (1.0 + self._gain / self._loss)
        else:
            self.value = 100.0 if self._gain != 0.0 else 50.0
        return self.value


class Atr:
    """SIMPLE average of true range (MT5's iATR), not Wilder's. The first bar counts high - low."""

    def __init__(self, period: int) -> None:
        if period < 1:
            raise ValueError("period must be >= 1")
        self._period = period
        self._ranges: deque[float] = deque()
        self._previous_close: float | None = None
        self.value: float | None = None

    def update(self, high: float, low: float, close: float) -> float | None:
        previous, self._previous_close = self._previous_close, close
        true_range = high - low if previous is None else max(high, previous) - min(low, previous)
        self._ranges.append(true_range)
        n = self._period
        if self.value is None:
            if len(self._ranges) == n:
                self.value = sum(self._ranges) / n
        else:
            self.value += (true_range - self._ranges.popleft()) / n
        return self.value
