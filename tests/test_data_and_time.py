from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ema_case.analysis import indicator_check
from ema_case.data import BARS_FILE, load_market
from ema_case.holdout import HoldoutLockedError
from ema_case.servertime import activity_by_season, season, to_server, to_utc
from ema_case.synthetic import write_sample


def server(*parts: int) -> datetime:
    return datetime(*parts)  # type: ignore[arg-type]  # noqa: DTZ001


def test_offset_follows_new_york_not_europe() -> None:
    def offset(t: datetime) -> timedelta:
        return t - to_utc(t).replace(tzinfo=None)

    assert offset(server(2024, 1, 10, 12)) == timedelta(hours=2)
    assert offset(server(2024, 7, 10, 12)) == timedelta(hours=3)
    assert offset(server(2024, 3, 20, 12)) == timedelta(hours=3)  # US already on summer time, EU not
    assert offset(server(2024, 10, 30, 12)) == timedelta(hours=3)  # EU already back, US not
    assert offset(server(2024, 3, 8, 23)) == timedelta(hours=2)
    assert offset(server(2024, 3, 11, 1)) == timedelta(hours=3)


@given(st.datetimes(datetime(2023, 1, 1), datetime(2027, 1, 1)))  # noqa: DTZ001
def test_round_trip_on_trading_days(moment: datetime) -> None:
    if moment.weekday() < 5:
        assert to_server(to_utc(moment)) == moment


def test_mixing_naive_and_aware_times_is_refused() -> None:
    with pytest.raises(ValueError, match="naive"):
        to_utc(datetime(2024, 1, 1, tzinfo=UTC))
    with pytest.raises(ValueError, match="aware"):
        to_server(server(2024, 1, 1))


def test_season_evidence_reads_the_offset_from_the_asian_peak() -> None:
    bars = [
        (server(2024, month, day, hour), 100 if hour == peak else 10)
        for month, day, peak in ((1, 10, 3), (3, 20, 4), (7, 10, 4))
        for hour in range(1, 24)
    ]
    table = activity_by_season(bars)
    assert {k: v["implied_utc_offset"] for k, v in table.items()} == {
        "US winter, EU winter": 2,
        "US summer, EU winter": 3,
        "US summer, EU summer": 3,
    }
    assert season(server(2024, 10, 30).date()) == "US summer, EU winter"


@pytest.fixture
def export(tmp_path: Path) -> Path:
    write_sample(tmp_path, server(2024, 5, 1, 1), 200)
    return tmp_path


def edit(folder: Path, index: int, **changes: str) -> None:
    with (folder / BARS_FILE).open(newline="") as file:
        rows = list(csv.DictReader(file))
    rows[index].update(changes)
    with (folder / BARS_FILE).open("w", newline="") as file:
        writer = csv.DictWriter(file, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_impossible_spreads_are_replaced_by_the_last_valid_one_and_listed(export: Path) -> None:
    edit(export, 9, spread="17")
    edit(export, 10, spread="-334610")
    edit(export, 11, spread="0")
    data = load_market(export)
    assert data.spread[9:12] == (Decimal("0.17"),) * 3
    assert [p for _, p in data.repaired] == [-334610, 0]


def test_first_bar_needs_a_valid_spread(export: Path) -> None:
    edit(export, 0, spread="0")
    with pytest.raises(ValueError, match="first bar"):
        load_market(export)


def test_holdout_bars_are_refused_without_permission(tmp_path: Path) -> None:
    write_sample(tmp_path, server(2026, 6, 30, 20), 10)
    with pytest.raises(HoldoutLockedError):
        load_market(tmp_path)
    assert len(load_market(tmp_path, holdout_opened=True).bars) == 10


def test_the_first_holdout_hour_is_already_locked(tmp_path: Path) -> None:
    write_sample(tmp_path, server(2026, 7, 1, 1), 1)
    with pytest.raises(HoldoutLockedError):
        load_market(tmp_path)


def test_indicator_check_notices_a_wrong_value(export: Path) -> None:
    assert set(indicator_check(load_market(export))["largest_difference"].values()) == {0.0}
    edit(export, 100, atr="99")
    check = indicator_check(load_market(export))
    assert check["largest_difference"]["atr"] > 50
    assert check["bit_identical"]["ema_fast"] == 200
