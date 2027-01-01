from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from honest_bt import Bars

from ema_case.analysis import _plus_months, monte_carlo, walk_forward
from ema_case.data import MarketData, load_market
from ema_case.execution import Position
from ema_case.periods import Period
from ema_case.synthetic import write_sample


def day(year: int, month: int, number: int = 1) -> datetime:
    return datetime(year, month, number)  # noqa: DTZ001


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> MarketData:
    folder = tmp_path_factory.mktemp("walk")
    write_sample(folder, day(2024, 1, 1), 2000, seed=5)
    return load_market(folder)


def test_walk_forward_chooses_without_the_test_data(data: MarketData) -> None:
    period = Period("p", day(2024, 1), day(2024, 4))
    (before,) = walk_forward(data, period, train_months=2, test_months=1)
    cut = next(i for i, t in enumerate(data.server) if t >= day(2024, 3))
    bars = Bars(
        [*data.bars[:cut], *(b._replace(open=b.open * 2, high=b.high * 2, low=b.low * 2, close=b.close * 2)
                             for b in data.bars[cut:])]
    )  # fmt: skip
    (after,) = walk_forward(replace(data, bars=bars), period, train_months=2, test_months=1)
    assert [before[k] for k in ("fast", "slow", "train_net")] == [after[k] for k in ("fast", "slow", "train_net")]
    assert before["test_net"] != after["test_net"]


def test_windows_do_not_overlap_and_stay_inside(data: MarketData) -> None:
    windows = walk_forward(data, Period("p", day(2024, 1), day(2024, 5)), train_months=1, test_months=1)
    assert [(w["train"], w["test"], w["test_end"]) for w in windows] == [
        ("2024-01-01", "2024-02-01", "2024-03-01"),
        ("2024-02-01", "2024-03-01", "2024-04-01"),
        ("2024-03-01", "2024-04-01", "2024-05-01"),
    ]
    assert _plus_months(day(2024, 11), 3) == day(2025, 2)


def positions(*nets: int) -> list[Position]:
    t, d = day(2024, 1), Decimal
    return [Position("buy", t, d(1), t, d(1), "tp", d(1), d(n), d(0), d(0)) for n in nets]


def test_monte_carlo_is_reproducible_and_bounded() -> None:
    sample = positions(100, -50, 30, -20, 60)
    a, b = monte_carlo(sample), monte_carlo(sample)
    assert a["net"] == b["net"]
    assert 5 * -50 <= a["net"][0] <= a["net"][1] <= a["net"][2] <= 5 * 100
    assert monte_carlo(positions(10, 10))["loss_probability"] == 0
    assert monte_carlo(positions(-10, -10))["factor_below_criterion"] == 1


def test_shuffled_drawdown_on_a_known_case() -> None:
    # Two trades, +1000 and -1000: the loss comes first (10 %) or second (1000 / 11000).
    values = set(monte_carlo(positions(1000, -1000))["drawdown_samples"].round(6))
    assert values == {0.1, 0.090909}


def test_committed_sample_can_be_recreated(tmp_path: Path) -> None:
    write_sample(tmp_path, day(2023, 12, 1).replace(hour=1), 1500)
    committed = Path(__file__).parents[1] / "data" / "sample"
    for path in tmp_path.iterdir():
        assert path.read_bytes() == (committed / path.name).read_bytes()
