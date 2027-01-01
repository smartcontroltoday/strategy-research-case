from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from helpers import MONDAY, D, market
from honest_bt import BacktestConfig, Bars, Target, run_backtest
from hypothesis import given, settings
from hypothesis import strategies as st

from ema_case.data import MarketData
from ema_case.execution import Costs, Run, drawdown, executions, simulate
from ema_case.periods import Period
from ema_case.strategy import NOTHING, Entry

LONG, SHORT = Entry(10, 2.0, 4.0), Entry(-10, 2.0, 4.0)
QUIET = (100, 100.5, 99.5, 100)


def trade(data: MarketData, orders: dict[int, Entry], costs: Costs | None = None) -> Run:
    answers = [orders.get(i, NOTHING) for i in range(len(data.bars))]
    return simulate(data, answers, range(len(data.bars)), costs)


def test_long_buys_at_ask_and_levels_start_at_the_fill() -> None:
    run = trade(market([QUIET, (100, 101, 99, 100), (100, 105, 100, 104)]), {0: LONG})
    (p,) = run.positions
    assert (p.entry_price, p.stop, p.target) == (D("100.20"), D("98.20"), D("104.20"))
    assert (p.exit_price, p.reason, p.gross) == (D("104.20"), "tp", D(40))
    assert p.entry_time == MONDAY + timedelta(hours=1)


def test_long_exit_triggers_on_bid() -> None:
    # Bid reaches 104.10. The ask is above the target of 104.20, but a long is closed at bid.
    run = trade(market([QUIET, (100, 104.1, 99, 100)]), {0: LONG})
    assert run.positions[0].reason == "end"


def test_short_sells_at_bid_and_stops_on_ask() -> None:
    # Bid high 101.80 stays below the stop of 102.00. The ask high 102.00 touches it.
    run = trade(market([QUIET, (100, 101.8, 99, 100)]), {0: SHORT})
    (p,) = run.positions
    assert (p.entry_price, p.exit_price, p.reason, p.gross) == (D(100), D(102), "sl", D(-20))


def test_short_target_needs_the_ask() -> None:
    touched_by_bid = trade(market([QUIET, (100, 101, 96, 100)]), {0: SHORT})
    assert touched_by_bid.positions[0].reason == "end"
    touched_by_ask = trade(market([QUIET, (100, 101, 95.8, 100)]), {0: SHORT})
    assert (touched_by_ask.positions[0].reason, touched_by_ask.positions[0].exit_price) == ("tp", D(96))


def test_each_bar_uses_its_own_spread() -> None:
    rows = [QUIET, QUIET, (100, 101.5, 99.5, 100)]
    assert trade(market(rows, ["0.20", "0.20", "0.20"]), {0: SHORT}).positions[0].reason == "end"
    assert trade(market(rows, ["0.20", "0.20", "0.50"]), {0: SHORT}).positions[0].reason == "sl"


def test_both_levels_in_one_bar_count_as_a_stop_and_are_marked() -> None:
    (p,) = trade(market([QUIET, (100, 110, 90, 100)]), {0: LONG}).positions
    assert (p.reason, p.ambiguous, p.exit_price) == ("sl", True, D("98.20"))


def test_gap_through_a_level_fills_at_the_open() -> None:
    worse = trade(market([QUIET, QUIET, (95, 96, 94, 95)]), {0: LONG}).positions[0]
    assert (worse.reason, worse.exit_price) == ("sl", D(95))
    better = trade(market([QUIET, QUIET, (106, 107, 105, 106)]), {0: LONG}).positions[0]
    assert (better.reason, better.exit_price) == ("tp", D(106))
    short = trade(market([QUIET, QUIET, (105, 106, 104, 105)]), {0: SHORT}).positions[0]
    assert (short.reason, short.exit_price) == ("sl", D("105.20"))


def test_signal_is_ignored_while_a_position_is_open_even_if_the_next_open_closes_it() -> None:
    gap = [QUIET, QUIET, (95, 96, 94, 95), QUIET, QUIET]
    assert len(trade(market(gap), {0: LONG, 1: SHORT}).positions) == 1
    # Closed inside bar 2, so the signal of bar 2 itself counts.
    assert len(trade(market(gap), {0: LONG, 2: SHORT}).positions) == 2


def test_signal_on_the_last_bar_is_never_filled() -> None:
    assert trade(market([QUIET, QUIET]), {1: LONG}).positions == ()


def test_signal_before_the_period_does_not_trade() -> None:
    data = market([QUIET] * 4)
    answers = [LONG, NOTHING, LONG, NOTHING]
    period = Period("p", data.server[1], data.server[3] + timedelta(hours=1))
    run = simulate(data, answers, period)
    assert [p.entry_time for p in run.positions] == [data.server[3]]


def test_open_position_is_closed_and_counted_at_the_end() -> None:
    (p,) = trade(market([QUIET, (100, 101, 99, 100.5)]), {0: LONG}).positions
    assert (p.reason, p.exit_price) == ("end", D("100.5"))
    (p,) = trade(market([QUIET, (100, 101, 99, 100.5)]), {0: SHORT}).positions
    assert (p.reason, p.exit_price) == ("end", D("100.70"))


def nights(first: datetime, last: datetime, entry: Entry) -> Decimal:
    run = trade(market([QUIET] * 3, times=[first - timedelta(hours=1), first, last]), {0: entry})
    return run.positions[0].swap


def test_swap_per_night_with_triple_wednesday_and_free_weekend() -> None:
    def at(day: int, hour: int = 12) -> datetime:
        return datetime(2024, 1, day, hour)  # noqa: DTZ001

    # Long: -50 points x 0.01 x 100 oz x 0.1 lot = -5.00 a night. Short: +1.00. 2024-01-08 is a Monday.
    assert nights(at(8, 11), at(8, 23), LONG) == 0
    assert nights(at(8), at(9), LONG) == D("-5.00")
    assert nights(at(10), at(11), LONG) == D("-15.00")
    assert nights(at(12), at(15), LONG) == D("-5.00")
    assert nights(at(8), at(15), SHORT) == D("7.00")


def test_swap_of_one_night_is_rounded_to_cents_before_adding() -> None:
    from dataclasses import replace

    from helpers import CONTRACT

    contract = replace(CONTRACT, swap_short=D("10.28863312"))
    assert contract.swap(D("0.1"), -1, D(10)) == D("10.30")  # seen in the MT5 deals; not 10.29


def test_slippage_and_commission() -> None:
    costs = Costs(slippage=D("0.10"), commission_per_lot=D(7))
    stopped = trade(market([QUIET, (100, 101, 90, 95)]), {0: LONG}, costs).positions[0]
    assert (stopped.entry_price, stopped.exit_price) == (D("100.30"), D("98.20"))  # stop 98.30 less slippage
    assert stopped.commission == D("-1.4")
    won = trade(market([QUIET, (100, 110, 99, 105)]), {0: LONG}, costs).positions[0]
    assert won.exit_price == won.target  # a limit order does not slip


def test_drawdown_uses_the_best_then_the_worst_price_of_a_bar() -> None:
    run = trade(market([QUIET, (100, 103.2, 99.2, 103.2)], "0.20"), {0: LONG})
    # Equity: best 10,000 + 30, worst 10,000 - 10.
    assert drawdown(run) == (D(10030) - D(9990)) / D(10030)


def test_drawdown_inside_a_bar_is_limited_by_the_stop() -> None:
    run = trade(market([QUIET, (100, 100, 50, 60)], "0.20"), {0: LONG})
    assert drawdown(run) == D(20) / D(10000)


def test_executions_follow_the_shared_contract() -> None:
    run = trade(market([QUIET, (100, 110, 99, 105)]), {0: LONG})
    rows = executions(run.positions, "XAUUSD")
    assert [r["side"] for r in rows] == ["buy", "sell"]
    assert rows[0]["ts"] == "2024-01-08T09:00:00+00:00"  # 11:00 server time, UTC+2
    assert list(rows[0]) == ["trade_id", "symbol", "side", "qty", "price", "ts", "commission"]


steps = st.lists(st.tuples(*[st.integers(-150, 150)] * 4), min_size=3, max_size=40)
orders = st.dictionaries(st.integers(0, 39), st.sampled_from([LONG, SHORT]), max_size=12)


def walk(moves: list[tuple[int, int, int, int]], gaps: bool) -> list[tuple[float, float, float, float]]:
    rows, price = [], 20_000
    for a, b, c, gap in moves:
        opening = price + (gap if gaps else 0)
        path = [opening, opening + a, opening + a + b, opening + a + b + c]
        rows.append((opening / 100, max(path) / 100, min(path) / 100, path[-1] / 100))
        price = path[-1]
    return rows


@given(steps, orders)
def test_money_adds_up_and_positions_never_overlap(
    moves: list[tuple[int, int, int, int]], chosen: dict[int, Entry]
) -> None:
    costs = Costs(slippage=D("0.05"), commission_per_lot=D(3))
    run = trade(market(walk(moves, gaps=True)), chosen, costs)
    assert run.deposit + run.net == run.equity[-1].close
    for a, b in zip(run.positions, run.positions[1:], strict=False):
        assert a.exit_time < b.entry_time
    for p in run.positions:
        assert p.net == p.direction * (p.exit_price - p.entry_price) * 10 + p.swap + p.commission
    assert all(m.worst <= m.close <= m.best for m in run.equity)


class Replay:
    """Gives honest_bt the absolute levels of one trade that is already known."""

    def __init__(self, entry_bar: int, target: Target) -> None:
        self.entry_bar, self.target = entry_bar, target

    def on_bar(self, history: Bars, /) -> Decimal:
        return self.target if len(history) >= self.entry_bar else Decimal(0)


@settings(max_examples=200)
@given(steps, st.integers(0, 10), st.sampled_from([1, -1]))
def test_same_fills_as_honest_bt_where_both_models_apply(
    moves: list[tuple[int, int, int, int]], when: int, way: int
) -> None:
    """Without a spread bid, ask and mid coincide, so the independent engine must agree.

    Levels lie half a tick off the price grid, because honest_bt does not fill a limit on a touch.
    """
    data = market(walk(moves, gaps=True), "0")
    when %= len(data.bars) - 1
    fill = data.bars[when + 1].open
    from dataclasses import replace

    fine = replace(data, contract=replace(data.contract, tick=D("0.005")))
    ours = trade(fine, {when: Entry(10 * way, 1.005, 2.005)}, Costs(swap=False)).positions[0]
    levels = {"stop_loss": fill - way * D("1.005"), "take_profit": fill + way * D("2.005")}
    theirs = run_backtest(data.bars, Replay(when + 1, Target(10 * way, **levels)), BacktestConfig(flatten_at_end=True))
    (trip,) = theirs.round_trips
    assert (trip.avg_entry_price, trip.avg_exit_price, trip.net_pnl) == (ours.entry_price, ours.exit_price, ours.net)
    assert theirs.trades[-1].reason == {"sl": "stop_loss", "tp": "take_profit", "end": "end_of_run"}[ours.reason]


def test_unknown_period_is_refused() -> None:
    data = market([QUIET])
    with pytest.raises(ValueError, match="no bars"):
        data.span(Period("later", datetime(2030, 1, 1), datetime(2031, 1, 1)))  # noqa: DTZ001
