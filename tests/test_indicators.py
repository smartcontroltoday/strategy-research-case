from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ema_case.indicators import Atr, Ema, Rsi

prices = st.lists(st.floats(1, 5000), min_size=1, max_size=80)


def test_ema_is_seeded_with_the_first_price() -> None:
    ema = Ema(3)  # alpha 0.5
    assert [ema.update(p) for p in (10.0, 20.0, 20.0)] == [10.0, 15.0, 17.5]


def test_rsi_seed_is_a_simple_average_then_wilder() -> None:
    rsi = Rsi(2)
    values = [rsi.update(p) for p in (10.0, 12.0, 11.0, 14.0)]
    # Seed: gain (2+0)/2 = 1, loss (0+1)/2 = 0.5. Then gain (1+3)/2 = 2, loss 0.5/2 = 0.25.
    assert values[:2] == [None, None]
    assert values[2:] == [pytest.approx(100 - 100 / 3), pytest.approx(100 - 100 / 9)]


def test_rsi_without_losses_or_movement() -> None:
    up, flat = Rsi(2), Rsi(2)
    assert [up.update(p) for p in (1.0, 2.0, 3.0)][-1] == 100.0
    assert [flat.update(p) for p in (1.0, 1.0, 1.0)][-1] == 50.0


def test_atr_is_a_simple_average_not_wilders() -> None:
    atr = Atr(2)
    # True ranges: 2 (high - low of the first bar), 5 (gap up from 10 to 15), 1, 1.
    bars = [(11.0, 9.0, 10.0), (15.0, 12.0, 14.0), (14.5, 13.5, 14.0), (14.5, 13.5, 14.0)]
    assert [atr.update(*b) for b in bars] == [None, 3.5, 3.0, 1.0]  # Wilder would give 2.25, 1.625


@given(prices)
def test_rsi_stays_in_range(values: list[float]) -> None:
    rsi = Rsi(14)
    for value in values:
        result = rsi.update(value)
        assert result is None or 0 <= result <= 100


@given(prices, st.integers(1, 30))
def test_ema_stays_between_the_extremes(values: list[float], period: int) -> None:
    ema = Ema(period)
    for i, value in enumerate(values):
        result = ema.update(value)
        seen = values[: i + 1]
        assert min(seen) - 1e-6 <= result <= max(seen) + 1e-6


@given(prices, st.integers(1, 20))
def test_atr_equals_the_average_recomputed_from_scratch(closes: list[float], period: int) -> None:
    atr, ranges, previous = Atr(period), [], None
    for close in closes:
        high, low = close + 1, close - 1
        got = atr.update(high, low, close)
        ranges.append(high - low if previous is None else max(high, previous) - min(low, previous))
        previous = close
        if len(ranges) >= period:
            assert got is not None
            assert math.isclose(got, sum(ranges[-period:]) / period, abs_tol=1e-6)
        else:
            assert got is None


@pytest.mark.parametrize("kind", [Ema, Rsi, Atr])
def test_period_must_be_positive(kind: type) -> None:
    with pytest.raises(ValueError, match="period"):
        kind(0)
