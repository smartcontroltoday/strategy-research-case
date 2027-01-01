from __future__ import annotations

import itertools
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from honest_bt import Bars, audit_lookahead, generate_bars

from ema_case.data import load_market
from ema_case.strategy import EmaRsiAtr, Entry, Params, quick_signals, signals

BARS = generate_bars(600, seed=3)
SIZE = Decimal(100)


def reference(closes: list[float], highs: list[float], lows: list[float]) -> list[int]:
    """The signal rules written a second time, on whole lists and without shared code."""

    def ema(n: int) -> list[float]:
        out = [closes[0]]
        for c in closes[1:]:
            out.append(out[-1] + (c - out[-1]) * 2 / (n + 1))
        return out

    fast, slow = ema(20), ema(50)
    moves = [0.0] + [b - a for a, b in itertools.pairwise(closes)]
    gain = sum(max(m, 0) for m in moves[1:15]) / 14
    loss = sum(max(-m, 0) for m in moves[1:15]) / 14
    out = [0] * 15
    for i in range(14, len(closes)):
        if i > 14:
            gain, loss = (gain * 13 + max(moves[i], 0)) / 14, (loss * 13 + max(-moves[i], 0)) / 14
            above, below = gain > loss, gain < loss  # RSI above or below 50
            if fast[i - 1] <= slow[i - 1] and fast[i] > slow[i] and above:
                out.append(1)
            elif fast[i - 1] >= slow[i - 1] and fast[i] < slow[i] and below:
                out.append(-1)
            else:
                out.append(0)
    return out


def test_signals_follow_the_written_rules() -> None:
    answers = quick_signals(BARS, Params(), SIZE)
    expected = reference(*([float(x) for x in xs] for xs in (BARS.closes(), BARS.highs(), BARS.lows())))
    assert [int(a.compare(0)) for a in answers] == expected
    assert expected.count(1) > 3
    assert expected.count(-1) > 3


def test_stop_and_target_distances_come_from_the_atr_of_the_signal_bar() -> None:
    answers = quick_signals(BARS, Params(), SIZE)
    index = next(i for i, a in enumerate(answers) if a)
    window = BARS[index - 14 : index + 1]
    ranges = [
        max(float(b.high), float(a.close)) - min(float(b.low), float(a.close)) for a, b in itertools.pairwise(window)
    ]
    atr = sum(ranges) / 14
    assert answers[index].stop_distance == pytest.approx(1.5 * atr)
    assert answers[index].target_distance == pytest.approx(3.0 * atr)
    assert abs(answers[index]) == 10  # 0.10 lot of 100 oz


def test_event_loop_and_quick_path_agree() -> None:
    def full(answers: list[Entry]) -> list[tuple[Decimal, float, float]]:
        return [(Decimal(a), a.stop_distance, a.target_distance) for a in answers]

    assert full(signals(BARS, Params(), SIZE)) == full(quick_signals(BARS, Params(), SIZE))


def test_no_look_ahead() -> None:
    assert audit_lookahead(BARS, EmaRsiAtr).passed
    # The audit compares sizes; this compares the distances too.
    cut = 400
    spoiled = Bars(
        [*BARS[:cut], *(b._replace(open=b.open * 2, high=b.high * 2, low=b.low * 2, close=b.close * 2)
                        for b in BARS[cut:])]
    )  # fmt: skip
    a, b = (signals(x, Params(), SIZE)[:cut] for x in (BARS, spoiled))
    assert [(x, x.stop_distance) for x in a] == [(x, x.stop_distance) for x in b]


def test_a_shorter_history_restarts_the_indicators() -> None:
    strategy = EmaRsiAtr()
    strategy.on_bar(BARS)
    strategy.on_bar(BARS[:100])
    assert strategy.slow.value == pytest.approx(slow_ema(BARS[:100]))


def slow_ema(bars: Bars) -> float:
    fresh = EmaRsiAtr()
    fresh.on_bar(bars)
    assert fresh.slow.value is not None
    return fresh.slow.value


@pytest.mark.parametrize("bad", [{"fast": 50, "slow": 50}, {"stop_atr": 0}, {"lots": Decimal(0)}])
def test_bad_parameters_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"must be|need"):
        Params(**bad)  # type: ignore[arg-type]


def test_defaults_are_the_specified_values() -> None:
    p = Params()
    assert (p.fast, p.slow, p.rsi, p.rsi_level, p.atr) == (20, 50, 14, 50.0, 14)
    assert (p.stop_atr, p.target_atr, p.lots) == (1.5, 3.0, Decimal("0.10"))


def test_sample_file_is_used_unchanged() -> None:
    data = load_market(Path(__file__).parents[1] / "data" / "sample")
    assert data.server[0] == datetime(2023, 12, 1, 1)  # noqa: DTZ001
    assert len(data.bars) == 1500


def test_rsi_level_filters_crosses() -> None:
    bars = generate_bars(3000, seed=4)
    unfiltered = quick_signals(bars, Params(rsi_level=-1), SIZE)  # every upward cross, no downward one
    strict = quick_signals(bars, Params(rsi_level=55), SIZE)
    strategy, expected = EmaRsiAtr(Params(rsi_level=-1), SIZE), []
    for index, bar in enumerate(bars):
        strategy.update(bar)
        if unfiltered[index] and strategy.rsi.value is not None and strategy.rsi.value > 55:
            expected.append(index)
    assert [i for i, a in enumerate(strict) if a > 0] == expected
    assert 0 < len(expected) < sum(a > 0 for a in unfiltered)
